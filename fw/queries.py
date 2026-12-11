"""The query workload (Q1-Q8). Parameters use pymysql's %(name)s style."""
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from .db import scalar


@dataclass
class Query:
    qid: str
    title: str
    question: str
    operations: str
    sql: str
    params: dict = field(default_factory=dict)


QUERIES = {
    "Q1": Query(
        "Q1", "Worst routes in a month",
        "Which origin-destination routes had the worst average arrival delay in a given "
        "month, among routes with at least N operated flights?",
        "range selection on flight_date; two joins to airport; GROUP BY; HAVING; ORDER BY; LIMIT",
        """SELECT o.iata_code AS origin, d.iata_code AS dest,
       COUNT(*)                   AS flights,
       ROUND(AVG(f.arr_delay), 1) AS avg_arr_delay_min
FROM flight f
JOIN airport o ON o.airport_id = f.origin_id
JOIN airport d ON d.airport_id = f.dest_id
WHERE f.flight_date >= %(month_start)s AND f.flight_date < %(month_end)s
  AND f.cancelled = 0 AND f.diverted = 0
GROUP BY o.iata_code, d.iata_code
HAVING COUNT(*) >= %(min_flights)s
ORDER BY avg_arr_delay_min DESC
LIMIT 20"""),

    "Q2": Query(
        "Q2", "Late departures from one airport",
        "Which flights left a given airport 15 or more minutes late between two dates, "
        "worst first?",
        "equality + range selection (index-sensitive); join to airport; ORDER BY; LIMIT",
        """SELECT f.flight_date, f.carrier_code, f.flight_number, d.iata_code AS dest,
       f.sched_dep_utc, f.dep_delay
FROM flight f
JOIN airport d ON d.airport_id = f.dest_id
WHERE f.origin_id = %(origin_id)s
  AND f.flight_date BETWEEN %(start)s AND %(end)s
  AND f.dep_delay >= %(min_delay)s
ORDER BY f.dep_delay DESC
LIMIT 100"""),

    "Q3": Query(
        "Q3", "On-time share by carrier and month",
        "What share of each carrier's operated flights arrived less than 15 minutes late, "
        "by month? (DOT's on-time definition.)",
        "full-table aggregation; join to carrier; GROUP BY two columns; ORDER BY",
        """SELECT c.carrier_name,
       DATE_FORMAT(f.flight_date, '%%Y-%%m')   AS month,
       COUNT(*)                                AS operated_flights,
       ROUND(100 * AVG(f.arr_delay < 15), 1)   AS on_time_pct
FROM flight f
JOIN carrier c ON c.carrier_code = f.carrier_code
WHERE f.cancelled = 0 AND f.diverted = 0
GROUP BY c.carrier_name, month
ORDER BY c.carrier_name, month"""),

    "Q4": Query(
        "Q4", "Weather at the origin for weather-coded delays",
        "For flights whose carrier reported a weather delay, what was the weather at the "
        "origin in the departure hour, compared with flights delayed for other causes and "
        "flights that were not delayed?",
        "three-table join (flight, flight_delay_cause, weather_hourly on a composite key); "
        "CASE; GROUP BY",
        """SELECT CASE WHEN c.flight_id IS NULL THEN '3 not delayed 15+ min'
            WHEN c.weather_min > 0    THEN '1 weather delay reported'
            ELSE '2 delayed, other cause' END        AS flight_group,
       COUNT(*)                                     AS flights,
       ROUND(AVG(w.precip_mm), 2)                   AS avg_precip_mm,
       ROUND(AVG(w.snowfall_cm), 2)                 AS avg_snowfall_cm,
       ROUND(AVG(w.gust_kmh), 1)                    AS avg_gust_kmh,
       ROUND(100 * AVG(w.weather_code >= 51), 1)    AS pct_hours_with_precip_code
FROM flight f
LEFT JOIN flight_delay_cause c ON c.flight_id = f.flight_id
JOIN weather_hourly w ON w.airport_id = f.origin_id AND w.obs_hour_utc = f.dep_hour_utc
WHERE f.flight_date BETWEEN %(start)s AND %(end)s
  AND f.cancelled = 0 AND f.diverted = 0
GROUP BY flight_group
ORDER BY flight_group"""),

    "Q5": Query(
        "Q5", "Delay risk by departure hour at one airport",
        "At a given airport, which scheduled (local) departure hour has the highest share of "
        "departures that left 15+ minutes late?",
        "equality selection; GROUP BY a column; HAVING; ORDER BY an aggregate",
        """SELECT f.sched_dep_local_hour                  AS local_hour,
       COUNT(*)                                AS departures,
       ROUND(100 * AVG(f.dep_delay >= 15), 1)  AS pct_late_15,
       ROUND(AVG(f.dep_delay), 1)              AS avg_dep_delay_min
FROM flight f
WHERE f.origin_id = %(origin_id)s AND f.cancelled = 0
GROUP BY f.sched_dep_local_hour
HAVING COUNT(*) >= %(min_flights)s
ORDER BY pct_late_15 DESC"""),

    "Q6": Query(
        "Q6", "One aircraft's day",
        "For one aircraft (tail number) on one UTC day, what legs did it fly, in order, and "
        "how late was each? Shows a delay carrying forward through the day.",
        "selective equality + range on a second column; ORDER BY that column (index-provided "
        "order); two joins to airport",
        """SELECT f.sched_dep_utc, f.carrier_code, f.flight_number,
       o.iata_code AS origin, d.iata_code AS dest, f.dep_delay, f.arr_delay
FROM flight f
JOIN airport o ON o.airport_id = f.origin_id
JOIN airport d ON d.airport_id = f.dest_id
WHERE f.tail_number = %(tail)s
  AND f.sched_dep_utc >= %(day_start)s AND f.sched_dep_utc < %(day_end)s
ORDER BY f.sched_dep_utc"""),

    "Q7": Query(
        "Q7", "Cancellations in bad-weather hours",
        "At the 20 busiest airports, how does the cancellation rate for departures scheduled "
        "in heavy-precipitation, snow, or high-gust hours compare with other hours?",
        "derived table (top-N by GROUP BY); join to weather_hourly on a composite key; "
        "conditional aggregation",
        """SELECT a.iata_code AS airport,
       SUM(x.severe)                                                    AS severe_hour_flights,
       ROUND(100 * SUM(x.severe * x.cancelled) / NULLIF(SUM(x.severe), 0), 2)   AS cancel_pct_severe,
       SUM(1 - x.severe)                                                AS other_flights,
       ROUND(100 * SUM((1 - x.severe) * x.cancelled) / NULLIF(SUM(1 - x.severe), 0), 2)
                                                                        AS cancel_pct_other
FROM (
    SELECT f.origin_id, f.cancelled,
           (COALESCE(w.precip_mm, 0)   >= %(precip_mm)s
         OR COALESCE(w.snowfall_cm, 0) >= %(snow_cm)s
         OR COALESCE(w.gust_kmh, 0)    >= %(gust_kmh)s) AS severe
    FROM flight f
    JOIN (SELECT origin_id FROM flight GROUP BY origin_id
          ORDER BY COUNT(*) DESC LIMIT 20) busiest ON busiest.origin_id = f.origin_id
    JOIN weather_hourly w ON w.airport_id = f.origin_id AND w.obs_hour_utc = f.dep_hour_utc
) x
JOIN airport a ON a.airport_id = x.origin_id
GROUP BY a.iata_code
ORDER BY cancel_pct_severe DESC"""),

    "Q8": Query(
        "Q8", "Most delayed flights of a week",
        "What were the 10 most delayed arrivals nationwide in a given week?",
        "range selection; ORDER BY with LIMIT (top-N, priority-queue sort); joins to airport",
        """SELECT f.flight_date, f.carrier_code, f.flight_number,
       o.iata_code AS origin, d.iata_code AS dest, f.arr_delay
FROM flight f
JOIN airport o ON o.airport_id = f.origin_id
JOIN airport d ON d.airport_id = f.dest_id
WHERE f.flight_date >= %(week_start)s AND f.flight_date < %(week_end)s
ORDER BY f.arr_delay DESC
LIMIT %(limit)s"""),
}


def airport_id(conn, iata: str) -> int:
    aid = scalar(conn, "SELECT airport_id FROM airport WHERE iata_code = %s", (iata.upper(),))
    if aid is None:
        raise ValueError(f"unknown airport code {iata}")
    return int(aid)


def default_context(conn) -> dict:
    """Data-dependent defaults: busiest airport, date range, a busy tail number."""
    lo, hi = (scalar(conn, "SELECT MIN(flight_date) FROM flight"),
              scalar(conn, "SELECT MAX(flight_date) FROM flight"))
    hub = scalar(conn, """SELECT a.iata_code FROM flight f JOIN airport a
                          ON a.airport_id = f.origin_id
                          WHERE f.flight_date BETWEEN %s AND %s
                          GROUP BY a.iata_code ORDER BY COUNT(*) DESC LIMIT 1""",
                 (lo, lo + timedelta(days=6)))
    tail_day = lo + timedelta(days=9)
    with conn.cursor() as cur:
        cur.execute("""SELECT tail_number FROM flight
                       WHERE flight_date = %s AND tail_number IS NOT NULL
                       GROUP BY tail_number ORDER BY COUNT(*) DESC LIMIT 1""", (tail_day,))
        row = cur.fetchone()
    return {"min_date": lo, "max_date": hi, "hub": hub,
            "tail": row[0] if row else None, "tail_day": tail_day}


def build_params(conn, qid: str, ctx: dict, **ui) -> dict:
    """Turn UI-level inputs into SQL parameters for one query."""
    lo: date = ctx["min_date"]
    if qid == "Q1":
        start = ui.get("month_start", lo.replace(day=1))
        end = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        return {"month_start": start, "month_end": end,
                "min_flights": ui.get("min_flights", 100)}
    if qid == "Q2":
        return {"origin_id": airport_id(conn, ui.get("airport", ctx["hub"])),
                "start": ui.get("start", lo), "end": ui.get("end", lo + timedelta(days=6)),
                "min_delay": ui.get("min_delay", 15)}
    if qid == "Q3":
        return {}
    if qid == "Q4":
        return {"start": ui.get("start", lo), "end": ui.get("end", ctx["max_date"])}
    if qid == "Q5":
        return {"origin_id": airport_id(conn, ui.get("airport", ctx["hub"])),
                "min_flights": ui.get("min_flights", 30)}
    if qid == "Q6":
        day = ui.get("day", ctx["tail_day"])
        start = datetime(day.year, day.month, day.day)
        return {"tail": ui.get("tail", ctx["tail"]), "day_start": start,
                "day_end": start + timedelta(days=1)}
    if qid == "Q7":
        return {"precip_mm": ui.get("precip_mm", 2.5), "snow_cm": ui.get("snow_cm", 1.0),
                "gust_kmh": ui.get("gust_kmh", 60)}
    if qid == "Q8":
        start = ui.get("week_start", lo)
        return {"week_start": start, "week_end": start + timedelta(days=7),
                "limit": ui.get("limit", 10)}
    raise KeyError(qid)


def write_sql_file(path) -> None:
    """sql/workload.sql: the workload in one readable file, for the report."""
    parts = ["-- Query workload. Parameters appear as %(name)s (pymysql style).\n"]
    for q in QUERIES.values():
        parts.append(f"-- {q.qid}. {q.title}\n-- {q.question}\n-- Operations: {q.operations}\n"
                     f"{q.sql.replace('%%', '%')};\n")
    path.write_text("\n".join(parts))
