"""Step 2: clean the raw files and write one load-ready CSV per table.

Main transformations:
  * BTS scheduled times are local hhmm at the origin airport. They are
    converted to UTC with the airport's tz database zone, so the six-month
    window's daylight-saving changes are handled and flights can be joined to
    hourly weather on (airport, UTC hour).
  * Scheduled arrival in UTC = scheduled departure in UTC + CRSElapsedTime.
  * Delay-cause minutes are split into their own table (BTS fills them only
    for flights that arrived 15+ minutes late).
"""
import json
import zipfile
from datetime import date, timedelta

import numpy as np
import pandas as pd

from .config import MONTHS, PROCESSED, RAW_REF, WEATHER_VARS
from .download import bts_zip_path, weather_path

NA = "\\N"  # NULL marker understood by LOAD DATA INFILE

BTS_COLS = [
    "Year", "Month", "DayofMonth", "Reporting_Airline", "Tail_Number",
    "Flight_Number_Reporting_Airline", "OriginAirportID", "Origin", "OriginCityName",
    "OriginState", "DestAirportID", "Dest", "DestCityName", "DestState", "CRSDepTime",
    "DepDelay", "CRSArrTime", "ArrDelay", "Cancelled", "CancellationCode", "Diverted",
    "CRSElapsedTime", "Distance", "CarrierDelay", "WeatherDelay", "NASDelay",
    "SecurityDelay", "LateAircraftDelay",
]

CANCELLATION_REASONS = [("A", "Carrier"), ("B", "Weather"),
                        ("C", "National Air System"), ("D", "Security")]

# Used only if the BTS carrier lookup could not be downloaded.
FALLBACK_CARRIERS = {
    "9E": "Endeavor Air", "AA": "American Airlines", "AS": "Alaska Airlines",
    "B6": "JetBlue Airways", "DL": "Delta Air Lines", "F9": "Frontier Airlines",
    "G4": "Allegiant Air", "HA": "Hawaiian Airlines", "MQ": "Envoy Air",
    "NK": "Spirit Air Lines", "OH": "PSA Airlines", "OO": "SkyWest Airlines",
    "UA": "United Air Lines", "WN": "Southwest Airlines", "YX": "Republic Airline",
    "QX": "Horizon Air", "ZW": "Air Wisconsin", "C5": "CommuteAir", "G7": "GoJet Airlines",
    "PT": "Piedmont Airlines", "YV": "Mesa Airlines", "EV": "ExpressJet Airlines",
}


# --------------------------------------------------------------- reading

def read_bts_month(month: str) -> pd.DataFrame:
    path = bts_zip_path(month)
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing; run `python pipeline.py download` first.")
    with zipfile.ZipFile(path) as zf:
        name = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
        with zf.open(name) as f:
            df = pd.read_csv(f, usecols=BTS_COLS, dtype=str, low_memory=False)
    return df


def _num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce")


# --------------------------------------------------------------- airports

def _openflights() -> pd.DataFrame:
    cols = ["of_id", "name", "city", "country", "iata", "icao", "lat", "lon", "alt",
            "utc_offset", "dst", "tz", "type", "source"]
    df = pd.read_csv(RAW_REF / "openflights_airports.dat", header=None, names=cols,
                     na_values=["\\N"], keep_default_na=False, dtype=str)
    df = df[df["iata"].str.len() == 3]
    us = {"United States", "Puerto Rico", "Virgin Islands", "Guam",
          "Northern Mariana Islands", "American Samoa"}
    df["us"] = df["country"].isin(us)
    df = df.sort_values("us", ascending=False).drop_duplicates("iata")
    return df[["iata", "name", "lat", "lon", "tz"]]


def _ourairports() -> pd.DataFrame:
    path = RAW_REF / "ourairports_airports.csv"
    if not path.exists():
        return pd.DataFrame(columns=["iata", "name", "lat", "lon"])
    df = pd.read_csv(path, usecols=["iata_code", "name", "latitude_deg", "longitude_deg",
                                    "iso_country", "type"], dtype=str, keep_default_na=False)
    df = df[df["iata_code"].str.len() == 3]
    df["us"] = df["iso_country"].isin(["US", "PR", "VI", "GU", "MP", "AS"])
    df = df.sort_values("us", ascending=False).drop_duplicates("iata_code")
    return df.rename(columns={"iata_code": "iata", "latitude_deg": "lat",
                              "longitude_deg": "lon"})[["iata", "name", "lat", "lon"]]


def build_airports(frames: list[pd.DataFrame], report: dict) -> pd.DataFrame:
    parts = []
    for df in frames:
        for side in ("Origin", "Dest"):
            p = df[[f"{side}AirportID", side, f"{side}CityName", f"{side}State"]].copy()
            p.columns = ["airport_id", "iata_code", "city_name", "state"]
            parts.append(p.drop_duplicates())
    ap = pd.concat(parts).drop_duplicates("airport_id", keep="last")
    ap["airport_id"] = ap["airport_id"].astype(int)
    ap["city"] = ap["city_name"].str.split(",").str[0].str.strip()

    of = _openflights()
    ap = ap.merge(of, how="left", left_on="iata_code", right_on="iata").reset_index(drop=True)
    # Coordinates are read as text; make them numeric before any assignment
    # (pandas 3 refuses to put a float into a string column).
    ap["lat"] = pd.to_numeric(ap["lat"], errors="coerce")
    ap["lon"] = pd.to_numeric(ap["lon"], errors="coerce")
    ap["coord_source"] = pd.Series([None] * len(ap), dtype=object)
    ap.loc[ap["lat"].notna() & ap["lon"].notna() & ap["tz"].notna(),
           "coord_source"] = "openflights"

    missing = ap["coord_source"].isna()
    if missing.any():
        # Fallback: OurAirports coordinates, time zone computed from them.
        from timezonefinder import TimezoneFinder
        oa = _ourairports()
        oa["lat"] = pd.to_numeric(oa["lat"], errors="coerce")
        oa["lon"] = pd.to_numeric(oa["lon"], errors="coerce")
        fb = ap.loc[missing, ["iata_code"]].merge(
            oa.rename(columns={"name": "oa_name"}), how="left",
            left_on="iata_code", right_on="iata")
        fb.index = ap.index[missing]
        fb = fb[fb["lat"].notna() & fb["lon"].notna()]
        tf = TimezoneFinder()
        fb["tz"] = [tf.timezone_at(lat=a, lng=b) for a, b in zip(fb["lat"], fb["lon"])]
        fb = fb[fb["tz"].notna()]
        if len(fb):
            ap.loc[fb.index, "lat"] = fb["lat"]
            ap.loc[fb.index, "lon"] = fb["lon"]
            ap.loc[fb.index, "tz"] = fb["tz"]
            ap.loc[fb.index, "name"] = ap.loc[fb.index, "name"].fillna(fb["oa_name"])
            ap.loc[fb.index, "coord_source"] = "ourairports"

    unresolved = ap[ap["coord_source"].isna()]["iata_code"].tolist()
    report["airports"] = {
        "total": int(len(ap)),
        "openflights": int((ap["coord_source"] == "openflights").sum()),
        "ourairports_fallback": int((ap["coord_source"] == "ourairports").sum()),
        "unresolved": unresolved,
    }
    ap = ap[ap["coord_source"].notna()].copy()
    ap["latitude"] = ap["lat"].astype(float).round(6)
    ap["longitude"] = ap["lon"].astype(float).round(6)
    ap["name"] = ap["name"].fillna(ap["iata_code"]).str.slice(0, 100)
    ap["city"] = ap["city"].str.slice(0, 60)
    return ap[["airport_id", "iata_code", "name", "city", "state", "latitude", "longitude",
               "tz", "coord_source"]].rename(columns={"tz": "tz_name"}).sort_values("airport_id")


def build_carriers(codes) -> pd.DataFrame:
    names = dict(FALLBACK_CARRIERS)
    path = RAW_REF / "carriers.csv"
    if path.exists():
        try:
            lk = pd.read_csv(path, dtype=str)
            names.update(dict(zip(lk.iloc[:, 0], lk.iloc[:, 1])))
        except Exception:
            pass
    rows = [(c, names.get(c, c)) for c in sorted(codes)]
    return pd.DataFrame(rows, columns=["carrier_code", "carrier_name"])


# --------------------------------------------------------------- flights

def _hhmm_to_minutes(s: pd.Series) -> pd.Series:
    v = _num(s)
    return (v // 100) * 60 + (v % 100)


def _local_to_utc(local: pd.Series, tz: pd.Series) -> pd.Series:
    """Localize naive local datetimes per tz zone, then convert to naive UTC."""
    out = pd.Series(pd.NaT, index=local.index, dtype="datetime64[ns]")
    for zone, idx in local.groupby(tz).groups.items():
        part = local.loc[idx]
        # Ambiguous times (the repeated hour when DST ends) are read as
        # standard time; nonexistent times (the skipped hour) shift forward.
        loc = part.dt.tz_localize(zone, ambiguous=np.zeros(len(part), dtype=bool),
                                  nonexistent="shift_forward")
        out.loc[idx] = loc.dt.tz_convert("UTC").dt.tz_localize(None).values
    return out


def transform_month(raw: pd.DataFrame, airports: pd.DataFrame, report: dict) -> tuple:
    stats = {"rows_read": int(len(raw))}
    df = raw.copy()
    df["flight_date"] = pd.to_datetime(dict(year=_num(df["Year"]), month=_num(df["Month"]),
                                            day=_num(df["DayofMonth"])))
    df["origin_id"] = _num(df["OriginAirportID"]).astype("Int64")
    df["dest_id"] = _num(df["DestAirportID"]).astype("Int64")

    tz = airports.set_index("airport_id")["tz_name"]
    df["origin_tz"] = df["origin_id"].map(tz)
    df["dest_tz"] = df["dest_id"].map(tz)
    bad_airport = df["origin_tz"].isna() | df["dest_tz"].isna()
    dep_min = _hhmm_to_minutes(df["CRSDepTime"])
    bad_time = dep_min.isna()
    stats["dropped_unknown_airport"] = int(bad_airport.sum())
    stats["dropped_missing_sched_time"] = int((bad_time & ~bad_airport).sum())
    keep = ~(bad_airport | bad_time)
    df, dep_min = df[keep].copy(), dep_min[keep]

    # Scheduled departure: local hhmm (2400 rolls to the next day) -> UTC.
    dep_local = df["flight_date"] + pd.to_timedelta(dep_min, unit="m")
    df["sched_dep_utc"] = _local_to_utc(dep_local, df["origin_tz"])
    df["sched_dep_local_hour"] = (dep_min // 60).clip(upper=23).astype(int)

    # Scheduled arrival: departure + scheduled elapsed time. If BTS left the
    # elapsed time empty, use the local hhmm at the destination instead.
    elapsed = _num(df["CRSElapsedTime"])
    df["sched_arr_utc"] = df["sched_dep_utc"] + pd.to_timedelta(elapsed, unit="m")
    no_elapsed = elapsed.isna()
    if no_elapsed.any():
        arr_min = _hhmm_to_minutes(df.loc[no_elapsed, "CRSArrTime"]).fillna(0)
        arr_local = df.loc[no_elapsed, "flight_date"] + pd.to_timedelta(arr_min, unit="m")
        arr_utc = _local_to_utc(arr_local, df.loc[no_elapsed, "dest_tz"])
        arr_utc = arr_utc.where(arr_utc >= df.loc[no_elapsed, "sched_dep_utc"],
                                arr_utc + pd.Timedelta(days=1))
        df.loc[no_elapsed, "sched_arr_utc"] = arr_utc
    stats["arrival_from_local_hhmm"] = int(no_elapsed.sum())

    df["dep_hour_utc"] = df["sched_dep_utc"].dt.floor("h")
    df["arr_hour_utc"] = df["sched_arr_utc"].dt.floor("h")

    df["carrier_code"] = df["Reporting_Airline"].str.strip()
    df["flight_number"] = _num(df["Flight_Number_Reporting_Airline"]).astype("Int64")
    df["tail_number"] = df["Tail_Number"].str.strip().replace("", np.nan)
    df["cancelled"] = _num(df["Cancelled"]).fillna(0).astype(int)
    df["diverted"] = _num(df["Diverted"]).fillna(0).astype(int)
    df["dep_delay"] = _num(df["DepDelay"]).round().astype("Int64")
    df["arr_delay"] = _num(df["ArrDelay"]).round().astype("Int64")
    df.loc[df["cancelled"] == 1, ["dep_delay", "arr_delay"]] = pd.NA
    df.loc[df["diverted"] == 1, "arr_delay"] = pd.NA
    code = df["CancellationCode"].str.strip()
    df["cancellation_code"] = code.where(code.isin([c for c, _ in CANCELLATION_REASONS]))
    df["distance"] = _num(df["Distance"]).round().astype("Int64")

    before = len(df)
    df = df.drop_duplicates(["carrier_code", "flight_number", "flight_date", "origin_id"])
    stats["dropped_duplicate_natural_key"] = int(before - len(df))
    stats["rows_kept"] = int(len(df))
    stats["cancelled"] = int(df["cancelled"].sum())
    stats["diverted"] = int(df["diverted"].sum())
    stats["missing_tail_number"] = int(df["tail_number"].isna().sum())

    cause_cols = {"CarrierDelay": "carrier_min", "WeatherDelay": "weather_min",
                  "NASDelay": "nas_min", "SecurityDelay": "security_min",
                  "LateAircraftDelay": "late_aircraft_min"}
    causes = df[list(cause_cols)].apply(_num)
    has_cause = causes.notna().all(axis=1)
    stats["flights_with_delay_cause"] = int(has_cause.sum())
    return df, causes[has_cause].rename(columns=cause_cols).round().astype(int), stats


FLIGHT_COLS = ["flight_id", "flight_date", "carrier_code", "flight_number", "tail_number",
               "origin_id", "dest_id", "sched_dep_utc", "sched_arr_utc", "dep_hour_utc",
               "arr_hour_utc", "sched_dep_local_hour", "dep_delay", "arr_delay", "cancelled",
               "cancellation_code", "diverted", "distance"]
CAUSE_COLS = ["flight_id", "carrier_min", "weather_min", "nas_min", "security_min",
              "late_aircraft_min"]


def _write(df: pd.DataFrame, name: str, append: bool = False) -> None:
    df.to_csv(PROCESSED / f"{name}.csv", index=False, header=not append, na_rep=NA,
              mode="a" if append else "w", date_format="%Y-%m-%d %H:%M:%S")


def weather_range(months=MONTHS) -> tuple[str, str]:
    """UTC date range that covers every scheduled hour in the chosen months."""
    first = date.fromisoformat(months[0] + "-01")
    y, m = map(int, months[-1].split("-"))
    last = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))
    return str(first - timedelta(days=1)), str(last + timedelta(days=2))


def transform_flights(months=MONTHS) -> dict:
    report = {"months": list(months), "per_month": {}}
    print("  reading BTS months for the airport list")
    frames = [read_bts_month(m)[["OriginAirportID", "Origin", "OriginCityName", "OriginState",
                                 "DestAirportID", "Dest", "DestCityName", "DestState"]]
              for m in months]
    airports = build_airports(frames, report)
    del frames
    _write(airports, "airport")
    _write(pd.DataFrame(CANCELLATION_REASONS, columns=["code", "description"]),
           "cancellation_reason")

    next_id, carriers, first = 1, set(), True
    for month in months:
        df, causes, stats = transform_month(read_bts_month(month), airports, report)
        df["flight_id"] = np.arange(next_id, next_id + len(df))
        causes.insert(0, "flight_id", df.loc[causes.index, "flight_id"].values)
        next_id += len(df)
        carriers |= set(df["carrier_code"].unique())
        df["flight_date"] = df["flight_date"].dt.strftime("%Y-%m-%d")
        _write(df[FLIGHT_COLS], "flight", append=not first)
        _write(causes[CAUSE_COLS], "flight_delay_cause", append=not first)
        first = False
        report["per_month"][month] = stats
        print(f"  {month}: {stats['rows_read']:,} read, {stats['rows_kept']:,} kept")

    _write(build_carriers(carriers), "carrier")
    report["flights_total"] = int(next_id - 1)
    return report


def transform_weather(report: dict) -> dict:
    airports = pd.read_csv(PROCESSED / "airport.csv", na_values=[NA])
    rows, missing = [], []
    rename = {"temperature_2m": "temp_c", "precipitation": "precip_mm",
              "snowfall": "snowfall_cm", "wind_speed_10m": "wind_kmh",
              "wind_gusts_10m": "gust_kmh", "cloud_cover_low": "cloud_low_pct",
              "weather_code": "weather_code"}
    for aid in airports["airport_id"]:
        p = weather_path(int(aid))
        if not p.exists():
            missing.append(int(aid))
            continue
        hourly = json.loads(p.read_text())["hourly"]
        w = pd.DataFrame({k: hourly.get(k) for k in ["time"] + WEATHER_VARS})
        w.insert(0, "airport_id", int(aid))
        rows.append(w)
    w = pd.concat(rows, ignore_index=True).rename(columns=rename)
    w["obs_hour_utc"] = pd.to_datetime(w.pop("time"))
    for c in ("cloud_low_pct", "weather_code"):
        w[c] = _num(w[c]).round().astype("Int64")
    w = w.drop_duplicates(["airport_id", "obs_hour_utc"])
    _write(w[["airport_id", "obs_hour_utc", "temp_c", "precip_mm", "snowfall_cm", "wind_kmh",
              "gust_kmh", "cloud_low_pct", "weather_code"]], "weather_hourly")
    report["weather"] = {"airports_with_weather": int(len(rows)),
                         "airports_missing_weather": missing, "hourly_rows": int(len(w))}
    print(f"  weather: {len(w):,} hourly rows for {len(rows)} airports")
    return report
