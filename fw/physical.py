"""Physical-design alternatives for experiments F1-F4 and the app's Index Lab.

Experimental objects are named x_* so they can be removed without touching
the baseline schema. Experiment F1 also drops the origin foreign key: InnoDB
requires an index on every foreign-key column and creates one automatically,
so with the FK in place the "no index" design would still have INDEX(origin_id).
"""
import json
import time

from .config import MYSQL
from .db import cursor, scalar

DESIGNS = {
    "F1": {
        "no index": [],
        "(origin_id)": ["CREATE INDEX x_origin ON flight (origin_id)"],
        "(flight_date)": ["CREATE INDEX x_date ON flight (flight_date)"],
        "(origin_id, flight_date)": ["CREATE INDEX x_origin_date ON flight (origin_id, flight_date)"],
        "(flight_date, origin_id)": ["CREATE INDEX x_date_origin ON flight (flight_date, origin_id)"],
    },
    "F2": {
        "no index": [],
        "(arr_delay)": ["CREATE INDEX x_arr_delay ON flight (arr_delay)"],
        "(flight_date)": ["CREATE INDEX x_date ON flight (flight_date)"],
    },
    "F3": {
        "weather_hourly PK (airport_id, obs_hour_utc)": [],
        "copy of weather_hourly with no index": [],
    },
    "F4": {
        "no index": [],
        "(tail_number)": ["CREATE INDEX x_tail ON flight (tail_number)"],
        "(tail_number, sched_dep_utc)":
            ["CREATE INDEX x_tail_dep ON flight (tail_number, sched_dep_utc)"],
        "covering (tail_number, sched_dep_utc, carrier_code, flight_number, origin_id, "
        "dest_id, dep_delay, arr_delay)":
            ["CREATE INDEX x_tail_cover ON flight (tail_number, sched_dep_utc, carrier_code, "
             "flight_number, origin_id, dest_id, dep_delay, arr_delay)"],
    },
}

DROPS_ORIGIN_FK = {"F1"}
NOIDX_WEATHER = "x_weather_noidx"

# Recommended physical design, chosen from the F1, F2, F4 results. Named x_ like
# the experimental indexes, so every experiment starts by removing them.
RECOMMENDED = [
    # Q2, Q5: equality on origin_id + date range. Also serves the origin FK, so
    # InnoDB drops the fk_flight_origin index it had created implicitly.
    "CREATE INDEX x_rec_origin_date ON flight (origin_id, flight_date)",
    # Q6: one aircraft's legs in departure order, no filesort.
    "CREATE INDEX x_rec_tail_dep ON flight (tail_number, sched_dep_utc)",
    # Q8: top-N by arrival delay via a backward index scan.
    "CREATE INDEX x_rec_arr_delay ON flight (arr_delay)",
]


def experimental_indexes(conn) -> list[str]:
    with cursor(conn) as cur:
        cur.execute("""SELECT DISTINCT index_name FROM information_schema.statistics
                       WHERE table_schema = %s AND table_name = 'flight'
                         AND index_name LIKE 'x\\_%%'""", (MYSQL["database"],))
        return [r[0] for r in cur.fetchall()]


def origin_fk_exists(conn) -> bool:
    return bool(scalar(conn, """SELECT COUNT(*) FROM information_schema.table_constraints
                                WHERE table_schema = %s AND table_name = 'flight'
                                  AND constraint_name = 'fk_flight_origin'""",
                       (MYSQL["database"],)))


def flight_indexes(conn):
    """Current indexes on flight (one row per index, columns in order)."""
    from .db import fetch_df
    return fetch_df(conn, """
        SELECT index_name AS index_name,
               GROUP_CONCAT(column_name ORDER BY seq_in_index SEPARATOR ', ') AS columns,
               MAX(cardinality) AS cardinality
        FROM information_schema.statistics
        WHERE table_schema = %s AND table_name = 'flight'
        GROUP BY index_name ORDER BY index_name = 'PRIMARY' DESC, index_name""",
                    (MYSQL["database"],))


def _exec(conn, statements, log=print):
    with cursor(conn) as cur:
        for s in statements:
            t0 = time.perf_counter()
            cur.execute(s)
            if log:
                log(f"    {s}  ({time.perf_counter() - t0:.1f}s)")


def drop_experimental(conn, log=print) -> None:
    names = experimental_indexes(conn)
    # If an x_ index is the only index on origin_id while the FK exists (the
    # recommended design), MySQL refuses to drop it. Rebuild the FK's index first.
    if names and origin_fk_exists(conn) and "fk_flight_origin" not in set(
            flight_indexes(conn)["index_name"]):
        _exec(conn, ["CREATE INDEX fk_flight_origin ON flight (origin_id)"], log)
    if names:
        _exec(conn, ["ALTER TABLE flight " + ", ".join(f"DROP INDEX {n}" for n in names)], log)


def drop_origin_fk(conn, log=print) -> None:
    if origin_fk_exists(conn):
        _exec(conn, ["ALTER TABLE flight DROP FOREIGN KEY fk_flight_origin"], log)
    idx = {r for r in flight_indexes(conn)["index_name"]}
    if "fk_flight_origin" in idx:
        _exec(conn, ["ALTER TABLE flight DROP INDEX fk_flight_origin"], log)


def restore_baseline(conn, log=print) -> None:
    """Remove every x_* index and table; put the origin FK (and its index) back."""
    drop_experimental(conn, log)
    _exec(conn, [f"DROP TABLE IF EXISTS {NOIDX_WEATHER}"], None)
    if not origin_fk_exists(conn):
        # Rows were validated at load time, so skip re-validating 3M+ rows.
        _exec(conn, ["SET foreign_key_checks = 0",
                     "ALTER TABLE flight ADD CONSTRAINT fk_flight_origin FOREIGN KEY "
                     "(origin_id) REFERENCES airport(airport_id)",
                     "SET foreign_key_checks = 1"], log)
    _exec(conn, ["ANALYZE TABLE flight"], None)


def set_design(conn, experiment: str, design: str, log=print) -> None:
    drop_experimental(conn, log)
    if experiment in DROPS_ORIGIN_FK:
        drop_origin_fk(conn, log)
    elif not origin_fk_exists(conn):
        restore_baseline(conn, log)
    if experiment == "F3" and design.startswith("copy"):
        if not scalar(conn, """SELECT COUNT(*) FROM information_schema.tables
                               WHERE table_schema = %s AND table_name = %s""",
                      (MYSQL["database"], NOIDX_WEATHER)):
            _exec(conn, [f"CREATE TABLE {NOIDX_WEATHER} AS SELECT * FROM weather_hourly",
                         f"ANALYZE TABLE {NOIDX_WEATHER}"], log)
    _exec(conn, DESIGNS[experiment][design], log)
    _exec(conn, ["ANALYZE TABLE flight"], None)


def apply_recommended(conn, log=print) -> None:
    """Baseline + the three recommended indexes.

    InnoDB drops the index it created implicitly for the origin FK once another
    index (x_rec_origin_date) can enforce the FK, so that index goes away by itself.
    """
    restore_baseline(conn, log)
    _exec(conn, RECOMMENDED, log)
    if "fk_flight_origin" in set(flight_indexes(conn)["index_name"]):
        _exec(conn, ["ALTER TABLE flight DROP INDEX fk_flight_origin"], log)
    _exec(conn, ["ANALYZE TABLE flight"], None)


def current_design(conn) -> str:
    names = set(experimental_indexes(conn))
    if not names:
        return "baseline"
    if names == {"x_rec_origin_date", "x_rec_tail_dep", "x_rec_arr_delay"}:
        return "recommended"
    return "experiment: " + ", ".join(sorted(names))


def query_for(experiment: str, design: str, sql: str) -> str:
    if experiment == "F3" and design.startswith("copy"):
        return sql.replace("JOIN weather_hourly w", f"JOIN {NOIDX_WEATHER} w")
    return sql


def priority_queue_used(conn, sql: str, params=None):
    """Read the optimizer trace: did filesort use a bounded priority queue (top-N heap)?"""
    with cursor(conn) as cur:
        cur.execute("SET optimizer_trace = 'enabled=on'")
        cur.execute(sql, params)
        cur.fetchall()
        cur.execute("SELECT trace FROM information_schema.optimizer_trace")
        row = cur.fetchone()
        cur.execute("SET optimizer_trace = 'enabled=off'")
    if not row:
        return None

    def find(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if k == "filesort_priority_queue_optimization":
                    return v
                hit = find(v)
                if hit is not None:
                    return hit
        elif isinstance(node, list):
            for v in node:
                hit = find(v)
                if hit is not None:
                    return hit
        return None

    hit = find(json.loads(row[0]))
    if hit is None:
        return None
    return bool(hit.get("chosen", hit.get("usable", False)))
