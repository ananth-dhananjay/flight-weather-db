"""Step 3: create the schema and bulk-load the processed CSVs."""
import json
import time

from .config import PROCESSED, SQL_DIR
from .db import connect, cursor, run_script, scalar, fetch_df

# Parents before children.
TABLES = ["carrier", "airport", "cancellation_reason", "flight", "flight_delay_cause",
          "weather_hourly"]

INTEGRITY_CHECKS = {
    "flights with unknown origin": "SELECT COUNT(*) FROM flight f LEFT JOIN airport a "
                                   "ON a.airport_id = f.origin_id WHERE a.airport_id IS NULL",
    "flights with unknown destination": "SELECT COUNT(*) FROM flight f LEFT JOIN airport a "
                                        "ON a.airport_id = f.dest_id WHERE a.airport_id IS NULL",
    "flights with unknown carrier": "SELECT COUNT(*) FROM flight f LEFT JOIN carrier c "
                                    "ON c.carrier_code = f.carrier_code WHERE c.carrier_code IS NULL",
    "delay causes without a flight": "SELECT COUNT(*) FROM flight_delay_cause d LEFT JOIN flight f "
                                     "ON f.flight_id = d.flight_id WHERE f.flight_id IS NULL",
    "weather rows for unknown airport": "SELECT COUNT(*) FROM weather_hourly w LEFT JOIN airport a "
                                        "ON a.airport_id = w.airport_id WHERE a.airport_id IS NULL",
    "flights with no origin weather for their departure hour":
        "SELECT COUNT(*) FROM flight f LEFT JOIN weather_hourly w ON w.airport_id = f.origin_id "
        "AND w.obs_hour_utc = f.dep_hour_utc WHERE w.airport_id IS NULL",
}


def create_database() -> None:
    from .config import MYSQL
    conn = connect(database=False)
    with cursor(conn) as cur:
        cur.execute(f"CREATE DATABASE IF NOT EXISTS `{MYSQL['database']}` "
                    "CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci")
    conn.close()


def load_all() -> dict:
    create_database()
    conn = connect()
    with cursor(conn) as cur:
        try:
            cur.execute("SET GLOBAL local_infile = 1")
        except Exception:
            pass  # needs SYSTEM_VARIABLES_ADMIN; fine if already enabled
    run_script(conn, (SQL_DIR / "schema.sql").read_text())

    report = {"load_seconds": {}}
    with cursor(conn) as cur:
        cur.execute("SET foreign_key_checks = 0")
        cur.execute("SET unique_checks = 0")
        for table in TABLES:
            path = PROCESSED / f"{table}.csv"
            header = path.open().readline().strip().split(",")
            t0 = time.perf_counter()
            cur.execute(
                f"LOAD DATA LOCAL INFILE %s INTO TABLE {table} "
                "CHARACTER SET utf8mb4 FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '\"' "
                "LINES TERMINATED BY '\\n' IGNORE 1 LINES "
                f"({', '.join(header)})", (str(path),))
            secs = time.perf_counter() - t0
            rows = cur.rowcount
            cur.execute("SELECT @@warning_count")
            warnings = cur.fetchone()[0]
            report["load_seconds"][table] = round(secs, 1)
            report.setdefault("load_warnings", {})[table] = int(warnings)
            print(f"  {table:<20} {rows:>12,} rows  {secs:6.1f}s  {warnings} warnings")
        cur.execute("SET unique_checks = 1")
        cur.execute("SET foreign_key_checks = 1")
        for table in TABLES:
            cur.execute(f"ANALYZE TABLE {table}")
            cur.fetchall()

    print("  integrity checks")
    report["integrity"] = {}
    for name, sql in INTEGRITY_CHECKS.items():
        n = scalar(conn, sql)
        report["integrity"][name] = int(n)
        print(f"    {name:<58} {n:>10,}")
    report["tables"] = table_sizes(conn).to_dict(orient="records")
    conn.close()
    return report


def table_sizes(conn):
    """Exact row counts plus InnoDB data and index size per table."""
    from .config import MYSQL
    sizes = fetch_df(conn, """
        SELECT table_name AS `table`,
               ROUND(data_length / 1048576, 1)  AS data_mb,
               ROUND(index_length / 1048576, 1) AS index_mb
        FROM information_schema.tables
        WHERE table_schema = %s ORDER BY table_name""", (MYSQL["database"],))
    sizes["rows"] = [int(scalar(conn, f"SELECT COUNT(*) FROM `{t}`")) for t in sizes["table"]]
    return sizes[["table", "rows", "data_mb", "index_mb"]]


def write_report(report: dict) -> None:
    path = PROCESSED / "load_report.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    old.update(report)
    path.write_text(json.dumps(old, indent=2, default=str))
