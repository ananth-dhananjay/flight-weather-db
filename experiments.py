"""Physical-design experiments F1-F4.

    python experiments.py all            # run F1-F4, write results/experiments.{json,md}
    python experiments.py F1 F2          # run a subset
    python experiments.py restore        # put the baseline physical design back
    python experiments.py final          # apply the recommended indexes
    python experiments.py all --runs 3   # fewer timed runs per configuration

Every configuration is timed with EXPLAIN ANALYZE: 1 warm-up run, then the
median of --runs runs (default 5). Times are server-side (root operator's time
to last row), so network transfer and Python are excluded. The baseline design
is restored at the end, even if a run fails.
"""
import argparse
import json
import re
from datetime import timedelta

import pandas as pd

from fw.config import RESULTS
from fw.db import connect, cursor, explain_table, scalar, session_status, timed_runs
from fw.physical import (DESIGNS, apply_recommended, priority_queue_used, query_for,
                         restore_baseline, set_design)
from fw.queries import QUERIES, airport_id, build_params, default_context

RECORDS: list[dict] = []


def record(conn, experiment, design, condition, sql, params, runs, extra=None, session=None,
           focus="f"):
    with cursor(conn) as cur:
        for k, v in (session or {}).items():
            cur.execute(f"SET SESSION {k} = %s", (v,))
    merge0 = session_status(conn, "Sort_merge_passes")
    med, times, plan = timed_runs(conn, sql, params, runs=runs)
    merges = (session_status(conn, "Sort_merge_passes") - merge0) / (runs + 1)
    ex = explain_table(conn, sql, params)
    with cursor(conn) as cur:
        for k in (session or {}):
            cur.execute(f"SET SESSION {k} = DEFAULT")
    row = ex[ex["table"] == focus].iloc[0] if (ex["table"] == focus).any() else ex.iloc[0]
    key = row["key"] if pd.notna(row["key"]) else "-"
    rec = {
        "experiment": experiment, "design": design, "condition": condition,
        "median_ms": round(med, 2), "runs_ms": [round(t, 2) for t in times],
        "access_table": focus,
        "flight_access": f"{row['type']} / {key}",
        "est_rows": int(row["rows"]) if pd.notna(row["rows"]) else None,
        "extra": row["Extra"] if pd.notna(row["Extra"]) else "",
        "sort_merge_passes_per_run": round(merges, 1),
        "explain": ex.astype(object).where(ex.notna(), None).to_dict(orient="records"),
        "plan": plan,
    }
    rec.update(extra or {})
    RECORDS.append(rec)
    print(f"  {design[:44]:<44} | {condition[:34]:<34} | {rec['flight_access'][:30]:<30} "
          f"| {med:10.1f} ms")
    return rec


# Q8 without the airport joins. Here the LIMIT can be pushed into the sort (a top-N
# heap); with inner joins after the sort, MySQL cannot assume every sorted row
# survives the join, so it sorts every qualifying row.
Q8_SINGLE = ("SELECT f.flight_date, f.carrier_code, f.flight_number, f.arr_delay\n"
             "FROM flight f\nWHERE f.flight_date >= %(week_start)s AND f.flight_date < "
             "%(week_end)s\nORDER BY f.arr_delay DESC\nLIMIT %(limit)s")


def no_limit(sql: str) -> str:
    return re.sub(r"\nLIMIT %\(limit\)s", "", sql)


def hinted(sql: str, hint: str) -> str:
    return sql.replace("FROM flight f", f"FROM flight f {hint}", 1)


def small_airport(conn, lo, hi) -> str:
    """An airport near the 60th percentile of departures: a real but small airport."""
    with cursor(conn) as cur:
        cur.execute("""SELECT a.iata_code, COUNT(*) n FROM flight f
                       JOIN airport a ON a.airport_id = f.origin_id
                       WHERE f.flight_date BETWEEN %s AND %s
                       GROUP BY a.iata_code ORDER BY n DESC""", (lo, hi))
        rows = cur.fetchall()
    return rows[int(len(rows) * 0.6)][0]


# ------------------------------------------------------------------ F1

def run_f1(conn, ctx, runs):
    print("\nF1  Q2: selectivity, single vs composite index, column order")
    q = QUERIES["Q2"]
    lo, hi = ctx["min_date"], ctx["max_date"]
    small = small_airport(conn, lo, hi)
    conditions = []
    for code in (ctx["hub"], small):
        n = scalar(conn, "SELECT COUNT(*) FROM flight WHERE origin_id = %s",
                   (airport_id(conn, code),))
        for label, start, end in (("1 day", lo, lo), ("all months", lo, hi)):
            p = build_params(conn, "Q2", ctx, airport=code, start=start, end=end)
            conditions.append((f"{code} ({n:,} departures), {label}", p))
    for design in DESIGNS["F1"]:
        set_design(conn, "F1", design, log=None)
        for cond, p in conditions:
            record(conn, "F1", design, cond, q.sql, p, runs)

    print("\nF1-sweep  INDEX(flight_date) only: when does the optimizer stop using it?")
    set_design(conn, "F1", "(flight_date)", log=None)
    total = scalar(conn, "SELECT COUNT(*) FROM flight")
    span = (hi - lo).days
    for days in sorted({1, 7, 14, 30, 45, 60, 90, span + 1}):
        if days > span + 1:
            continue
        end = lo + timedelta(days=days - 1)
        p = build_params(conn, "Q2", ctx, airport=ctx["hub"], start=lo, end=end)
        in_range = scalar(conn, "SELECT COUNT(*) FROM flight WHERE flight_date BETWEEN %s AND %s",
                          (lo, end))
        frac = in_range / total
        cond = f"{days} days ({100 * frac:.1f}% of rows)"
        extra = {"range_days": days, "range_fraction": round(frac, 4)}
        record(conn, "F1-sweep", "optimizer's choice", cond, q.sql, p, runs, extra)
        record(conn, "F1-sweep", "FORCE INDEX (x_date)", cond,
               hinted(q.sql, "FORCE INDEX (x_date)"), p, runs, extra)
        record(conn, "F1-sweep", "IGNORE INDEX (x_date): table scan", cond,
               hinted(q.sql, "IGNORE INDEX (x_date)"), p, runs, extra)


# ------------------------------------------------------------------ F2

def run_f2(conn, ctx, runs):
    print("\nF2  Q8: explicit sort vs index-provided order; top-N vs full sort")
    q = QUERIES["Q8"]
    p = build_params(conn, "Q8", ctx)
    week = scalar(conn, "SELECT COUNT(*) FROM flight WHERE flight_date >= %s AND flight_date < %s",
                  (p["week_start"], p["week_end"]))
    variants = [("LIMIT 10", q.sql), ("LIMIT 10, flight table only (no joins)", Q8_SINGLE),
                (f"no LIMIT (sort all {week:,} rows of the week)", no_limit(q.sql))]
    for design in DESIGNS["F2"]:
        set_design(conn, "F2", design, log=None)
        for cond, sql in variants:
            pq = priority_queue_used(conn, sql, p) if cond.startswith("LIMIT") else None
            record(conn, "F2", design, cond, sql, p, runs, {"priority_queue": pq})

    print("\nF2-sort  no LIMIT, no index: sort_buffer_size vs merge passes")
    set_design(conn, "F2", "no index", log=None)
    for size in (32 * 1024, 256 * 1024, 1024 * 1024, 8 * 1024 * 1024):
        record(conn, "F2-sort", f"sort_buffer_size = {size // 1024} KB",
               f"no LIMIT ({week:,} rows)", no_limit(q.sql), p, runs,
               {"sort_buffer_bytes": size}, session={"sort_buffer_size": size})


# ------------------------------------------------------------------ F3

def run_f3(conn, ctx, runs):
    print("\nF3  Q4: index nested-loop join vs hash join")
    q = QUERIES["Q4"]
    lo, hi = ctx["min_date"], ctx["max_date"]
    conds = [("7 days", build_params(conn, "Q4", ctx, start=lo, end=lo + timedelta(days=6)), None),
             ("all months", build_params(conn, "Q4", ctx, start=lo, end=hi), None),
             ("all months, join_buffer_size = 32 MB",
              build_params(conn, "Q4", ctx, start=lo, end=hi), {"join_buffer_size": 32 << 20})]
    for design in DESIGNS["F3"]:
        set_design(conn, "F3", design, log=None)
        sql = query_for("F3", design, q.sql)
        for cond, p, sess in conds:
            if sess and not design.startswith("copy"):
                continue
            record(conn, "F3", design, cond, sql, p, runs, session=sess, focus="w")


# ------------------------------------------------------------------ F4

def run_f4(conn, ctx, runs):
    print("\nF4  Q6: index-provided order and covering index")
    q = QUERIES["Q6"]
    p = build_params(conn, "Q6", ctx)
    for design in DESIGNS["F4"]:
        set_design(conn, "F4", design, log=None)
        record(conn, "F4", design, f"tail {p['tail']}, {p['day_start']:%Y-%m-%d}", q.sql, p, runs)


RUNNERS = {"F1": run_f1, "F2": run_f2, "F3": run_f3, "F4": run_f4}


# ------------------------------------------------------------------ output

def write_results(conn) -> None:
    from fw.load import table_sizes
    version = scalar(conn, "SELECT VERSION()")
    bp = scalar(conn, "SELECT @@innodb_buffer_pool_size") / 1048576
    path = RESULTS / "experiments.json"
    old = json.loads(path.read_text())["records"] if path.exists() else []
    done = {r["experiment"] for r in RECORDS}
    records = [r for r in old if r["experiment"] not in done] + RECORDS
    sizes = table_sizes(conn)
    path.write_text(json.dumps({"mysql_version": version, "buffer_pool_mb": bp,
                                "tables": sizes.to_dict(orient="records"),
                                "records": records}, indent=2, default=str))

    lines = [f"# Physical-design experiments\n",
             f"MySQL {version}, InnoDB buffer pool {bp:.0f} MB. Times are the median of "
             f"EXPLAIN ANALYZE runs after one warm-up (server time to the root operator's "
             f"last row).\n", sizes.to_markdown(index=False), ""]
    df = pd.DataFrame(records)
    for exp, g in df.groupby("experiment", sort=True):
        lines.append(f"\n## {exp}\n")
        cols = ["design", "condition", "flight_access", "est_rows", "extra", "median_ms"]
        if g.get("access_table", pd.Series(dtype=str)).eq("w").any():
            g = g.rename(columns={"flight_access": "weather_access"})
            cols[2] = "weather_access"
        if (g["sort_merge_passes_per_run"] > 0).any():
            cols.append("sort_merge_passes_per_run")
        if "priority_queue" in g and g["priority_queue"].notna().any():
            cols.append("priority_queue")
        lines.append(g[cols].to_markdown(index=False))
        lines.append("\n<details><summary>EXPLAIN ANALYZE plans</summary>\n")
        for r in g.itertuples():
            lines.append(f"\n**{r.design} | {r.condition}**\n\n```\n{r.plan.strip()}\n```")
        lines.append("\n</details>\n")
    (RESULTS / "experiments.md").write_text("\n".join(lines))
    print(f"\nwrote {path} and {RESULTS / 'experiments.md'}")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("which", nargs="+", help="all | restore | final | F1 F2 F3 F4")
    ap.add_argument("--runs", type=int, default=5)
    args = ap.parse_args()
    conn = connect()
    if args.which == ["restore"]:
        restore_baseline(conn)
        return
    if args.which == ["final"]:
        apply_recommended(conn)
        return
    which = list(RUNNERS) if args.which == ["all"] else args.which
    ctx = default_context(conn)
    try:
        for w in which:
            RUNNERS[w](conn, ctx, args.runs)
    finally:
        print("\nrestoring baseline design")
        restore_baseline(conn, log=None)
        if RECORDS:
            write_results(conn)


if __name__ == "__main__":
    main()
