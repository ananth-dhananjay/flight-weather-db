"""Step 1: download raw data. Every download is cached, so reruns resume."""
import json
import time
import zipfile
from pathlib import Path

import pandas as pd
import requests

from .config import MONTHS, RAW_BTS, RAW_REF, RAW_WEATHER, WEATHER_VARS

BTS_URL = ("https://transtats.bts.gov/PREZIP/"
           "On_Time_Reporting_Carrier_On_Time_Performance_1987_present_{y}_{m}.zip")
OPENFLIGHTS_URL = "https://raw.githubusercontent.com/jpatokal/openflights/master/data/airports.dat"
OURAIRPORTS_URL = "https://raw.githubusercontent.com/davidmegginson/ourairports-data/main/airports.csv"
CARRIER_LOOKUP_URL = "https://www.transtats.bts.gov/Download_Lookup.asp?Y11x72=Y_haVdhR_PNeeVRef"
WEATHER_URL = "https://archive-api.open-meteo.com/v1/archive"

HEADERS = {"User-Agent": "DSCI551-course-project (flight delays and airport weather)"}


def bts_zip_path(month: str) -> Path:
    y, m = month.split("-")
    return RAW_BTS / f"ontime_{y}_{int(m)}.zip"


def _stream(url: str, dest: Path, verify=True) -> None:
    tmp = dest.with_suffix(dest.suffix + ".part")
    with requests.get(url, stream=True, timeout=300, headers=HEADERS, verify=verify) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    tmp.rename(dest)


def download_bts(months=MONTHS) -> None:
    for month in months:
        dest = bts_zip_path(month)
        if dest.exists() and zipfile.is_zipfile(dest):
            print(f"  BTS {month}: cached ({dest.stat().st_size / 1e6:.1f} MB)")
            continue
        y, m = month.split("-")
        url = BTS_URL.format(y=y, m=int(m))
        print(f"  BTS {month}: downloading {url}")
        try:
            _stream(url, dest)
        except requests.exceptions.SSLError:
            # transtats has served incomplete certificate chains before.
            print("    TLS verification failed; retrying without verification (public data).")
            _stream(url, dest, verify=False)
        if not zipfile.is_zipfile(dest):
            dest.unlink()
            raise RuntimeError(f"{url} did not return a zip file. Download it in a browser "
                               f"and save it as {dest}.")
        print(f"    saved {dest.stat().st_size / 1e6:.1f} MB")


def download_reference() -> None:
    for name, url in [("openflights_airports.dat", OPENFLIGHTS_URL),
                      ("ourairports_airports.csv", OURAIRPORTS_URL)]:
        dest = RAW_REF / name
        if dest.exists():
            print(f"  {name}: cached")
            continue
        print(f"  {name}: downloading")
        _stream(url, dest)

    dest = RAW_REF / "carriers.csv"
    if not dest.exists():
        try:
            print("  carriers.csv: downloading BTS L_UNIQUE_CARRIERS lookup")
            _stream(CARRIER_LOOKUP_URL, dest)
        except Exception as exc:  # the transform step falls back to a built-in list
            print(f"    could not download carrier lookup ({exc}); using built-in names")


# ------------------------------------------------------------------ weather

def weather_path(airport_id: int) -> Path:
    return RAW_WEATHER / f"{airport_id}.json"


def download_weather(airports: pd.DataFrame, start: str, end: str, pause: float = 1.0) -> None:
    """One request per airport for the full date range, in UTC.

    UTC avoids Open-Meteo's fixed-offset handling of local time, which ignores
    daylight saving changes inside the requested range. A request longer than
    two weeks counts as several calls under the free tier, so the loop pauses
    between airports and waits out 429 responses.
    """
    todo = []
    for row in airports.itertuples():
        p = weather_path(row.airport_id)
        if p.exists():
            meta = json.loads(p.read_text()).get("_request", {})
            if meta.get("start") == start and meta.get("end") == end:
                continue
        todo.append(row)
    print(f"  weather: {len(airports) - len(todo)} airports cached, {len(todo)} to download "
          f"({start} to {end})")

    for i, row in enumerate(todo, 1):
        params = {
            "latitude": f"{row.latitude:.4f}", "longitude": f"{row.longitude:.4f}",
            "start_date": start, "end_date": end, "hourly": ",".join(WEATHER_VARS),
            "timezone": "UTC", "timeformat": "iso8601",
        }
        while True:
            r = requests.get(WEATHER_URL, params=params, timeout=120, headers=HEADERS)
            if r.status_code == 429:
                reason = r.json().get("reason", "") if r.headers.get("content-type", "").startswith(
                    "application/json") else r.text[:200]
                wait = 900 if "ourly" in reason else 65
                print(f"    rate limited ({reason.strip()}); waiting {wait}s")
                time.sleep(wait)
                continue
            if r.status_code >= 500:
                print(f"    server error {r.status_code}; retrying in 30s")
                time.sleep(30)
                continue
            r.raise_for_status()
            break
        payload = r.json()
        payload["_request"] = {"start": start, "end": end, "iata": row.iata_code}
        weather_path(row.airport_id).write_text(json.dumps(payload))
        if i % 25 == 0 or i == len(todo):
            print(f"    {i}/{len(todo)} airports")
        time.sleep(pause)
