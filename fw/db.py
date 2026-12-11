"""MySQL connection helpers."""
import re
import time
from contextlib import contextmanager
from statistics import median

import pymysql

from .config import MYSQL


def connect(database: bool = True, **extra):
    params = dict(MYSQL)
    if not database:
        params.pop("database")
    params.update(dict(local_infile=True, autocommit=True, charset="utf8mb4"))
    params.update(extra)
    return pymysql.connect(**params)


@contextmanager
def cursor(conn, dict_rows: bool = False):
    cur = conn.cursor(pymysql.cursors.DictCursor if dict_rows else None)
    try:
        yield cur
    finally:
        cur.close()


def run_script(conn, sql_text: str) -> None:
    """Run a file of ';'-terminated statements (no procedures)."""
    statements = [s.strip() for s in re.split(r";\s*\n", strip_comments(sql_text)) if s.strip()]
    with cursor(conn) as cur:
        for stmt in statements:
            cur.execute(stmt)


def strip_comments(sql_text: str) -> str:
    return "\n".join(l for l in sql_text.splitlines() if not l.strip().startswith("--"))


def fetch_df(conn, sql: str, params=None):
    import pandas as pd
    with cursor(conn) as cur:
        cur.execute(sql, params)
        cols = [c[0] for c in cur.description] if cur.description else []
        df = pd.DataFrame(cur.fetchall(), columns=cols)
    # DECIMAL results (AVG, ROUND) arrive as decimal.Decimal; use floats for charts.
    from decimal import Decimal
    for c in df.columns:
        if df[c].dtype == object and df[c].map(lambda v: isinstance(v, Decimal)).any():
            df[c] = df[c].map(lambda v: float(v) if isinstance(v, Decimal) else v)
    return df


def scalar(conn, sql: str, params=None):
    with cursor(conn) as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
        return row[0] if row else None


# ---------------------------------------------------------------- plans

_ACTUAL = re.compile(r"actual time=([\d.]+)\.\.([\d.]+) rows=([\d.e+]+) loops=(\d+)")


def explain_table(conn, sql: str, params=None):
    """Traditional EXPLAIN as a DataFrame (access type, key, rows, Extra)."""
    return fetch_df(conn, "EXPLAIN " + sql, params)


def explain_tree(conn, sql: str, params=None) -> str:
    with cursor(conn) as cur:
        cur.execute("EXPLAIN FORMAT=TREE " + sql, params)
        return cur.fetchone()[0]


def explain_analyze(conn, sql: str, params=None) -> str:
    with cursor(conn) as cur:
        cur.execute("EXPLAIN ANALYZE " + sql, params)
        return cur.fetchone()[0]


def root_time_ms(plan_text: str) -> float:
    """Time to the last row of the plan's root operator, from EXPLAIN ANALYZE."""
    m = _ACTUAL.search(plan_text)
    if not m:
        return float("nan")
    return float(m.group(2)) * int(m.group(4))


def timed_runs(conn, sql: str, params=None, runs: int = 5, warmup: int = 1):
    """Run EXPLAIN ANALYZE warmup+runs times.

    Returns (median server ms, list of ms, last plan). EXPLAIN ANALYZE executes
    the query in full and discards the rows inside the server, so the timing
    excludes network transfer and Python row handling.
    """
    times, plan = [], ""
    for i in range(warmup + runs):
        plan = explain_analyze(conn, sql, params)
        if i >= warmup:
            times.append(root_time_ms(plan))
    return median(times), times, plan


def wall_ms(conn, sql: str, params=None) -> tuple[float, "object"]:
    t0 = time.perf_counter()
    df = fetch_df(conn, sql, params)
    return (time.perf_counter() - t0) * 1000, df


def session_status(conn, name: str) -> int:
    with cursor(conn) as cur:
        cur.execute("SHOW SESSION STATUS LIKE %s", (name,))
        row = cur.fetchone()
        return int(row[1]) if row else 0
