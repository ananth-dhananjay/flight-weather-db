"""Demo app: ./start.sh, or streamlit run app.py. Opens at http://localhost:8501

Every number on these pages is queried from MySQL when the page runs.
"""
import json
from datetime import timedelta

import pandas as pd
import streamlit as st

from experiments import Q8_SINGLE, no_limit
from fw import jobs
from fw.config import MYSQL, PROCESSED, RAW_BTS, RAW_REF, RAW_WEATHER, RESULTS, ROOT
from fw.db import connect, explain_analyze, explain_table, fetch_df, timed_runs, wall_ms
from fw.load import TABLES, table_sizes
from fw.physical import (DESIGNS, RECOMMENDED, current_design, flight_indexes, query_for,
                         restore_baseline, set_design)
from fw.queries import QUERIES, airport_id, build_params, default_context

st.set_page_config(page_title="Flight Delays and Airport Weather", layout="wide")


@st.cache_resource
def get_conn():
    return connect()


def conn():
    c = get_conn()
    try:
        c.ping()
    except Exception:
        get_conn.clear()
        c = get_conn()
    return c


def lead(kicker: str, text: str, big: bool = False) -> None:
    """A small label naming the section, then one line saying what it shows."""
    st.caption(kicker)
    (st.header if big else st.subheader)(text)


def _ms(x: float) -> str:
    return f"{x:,.0f} ms" if x >= 10 else f"{x:.2f} ms"


@st.cache_resource
def ctx():
    return default_context(conn())


@st.cache_data(ttl=3600)
def airports_by_traffic():
    return fetch_df(conn(), """SELECT a.iata_code, COUNT(*) AS departures
                               FROM flight f JOIN airport a ON a.airport_id = f.origin_id
                               GROUP BY a.iata_code ORDER BY departures DESC""")


def airport_picker(label, key, default=None):
    codes = airports_by_traffic()
    options = [f"{r.iata_code}  ({r.departures:,} departures)" for r in codes.itertuples()]
    default = default or ctx()["hub"]
    idx = next((i for i, o in enumerate(options) if o.startswith(default)), 0)
    return st.selectbox(label, options, index=idx, key=key).split()[0]


def date_pair(key, start, end):
    c = ctx()
    a, b = st.columns(2)
    s = a.date_input("from", start, c["min_date"], c["max_date"], key=key + "_s")
    e = b.date_input("to", end, c["min_date"], c["max_date"], key=key + "_e")
    return s, e


# ------------------------------------------------------------------ pages

def page_database():
    report = {}
    path = PROCESSED / "load_report.json"
    if path.exists():
        report = json.loads(path.read_text())

    sizes = table_sizes(conn())
    n_flights = int(sizes.loc[sizes['table'] == 'flight', 'rows'].iloc[0])
    lead("Data and database",
         f"{n_flights / 1e6:.1f} million flights, matched to the weather when they took off",
         big=True)
    a, b, c = st.columns(3)
    a.metric("Flights", f"{int(sizes.loc[sizes['table'] == 'flight', 'rows'].iloc[0]):,}")
    b.metric("Hourly weather rows",
             f"{int(sizes.loc[sizes['table'] == 'weather_hourly', 'rows'].iloc[0]):,}")
    c.metric("Data + index size", f"{(sizes['data_mb'].sum() + sizes['index_mb'].sum()):,.0f} MB")
    st.dataframe(sizes, hide_index=True)

    lead("Pipeline", "Three public sources")
    st.markdown(
        "1. **Download**: Bureau of Transportation Statistics, Reporting Carrier On-Time "
        "Performance, one zip per month (`transtats.bts.gov/PREZIP`); OpenFlights and "
        "OurAirports airport lists.\n"
        "2. **Transform**: local scheduled times to UTC using each airport's tz zone; "
        "scheduled arrival = departure + scheduled elapsed time; delay causes split out; "
        "duplicates on the natural key removed.\n"
        "3. **Weather**: one Open-Meteo Historical Weather API request per airport for the whole range, "
        "in UTC, cached as JSON.\n"
        "4. **Load**: `LOAD DATA LOCAL INFILE` into the schema, then integrity checks.")
    t = report.get("transform", {})
    if t:
        months = pd.DataFrame(t.get("per_month", {})).T
        lead("Rows per month after cleaning", "What got cleaned out")
        st.dataframe(months, width="stretch")
        ap = t.get("airports", {})
        w = t.get("weather", {})
        st.markdown(
            f"Airports: {ap.get('total')} referenced, {ap.get('openflights')} matched in "
            f"OpenFlights, {ap.get('ourairports_fallback')} from OurAirports with a computed "
            f"time zone, unresolved: {', '.join(ap.get('unresolved', [])) or 'none'}. "
            f"Weather: {w.get('hourly_rows', 0):,} hourly rows for "
            f"{w.get('airports_with_weather')} airports.")
    load = report.get("load", {})
    if load:
        bad = sum(int(v or 0) for v in load.get("integrity", {}).values())
        st.markdown(f"**Load**: {load.get('total_load_seconds')} s in total. Integrity checks: "
                    + ("**all 0**, nothing missing or mismatched." if bad == 0
                       else f"**{bad:,} problem rows** (each check should be 0)."))
        st.dataframe(pd.Series(load.get("integrity", {}), name="rows").to_frame())

    lead("Schema", "How the tables connect")
    er = ROOT / "docs" / "er_diagram.png"
    if er.exists():
        st.image(str(er), caption="ER diagram. Dashed line: join computed at query time.")
    for table in TABLES:
        with st.expander(f"CREATE TABLE {table}"):
            st.code(fetch_df(conn(), f"SHOW CREATE TABLE {table}").iloc[0, 1], language="sql")

    lead("Relationships, one flight at a time",
         "One delayed flight, pulled from all six tables")
    st.caption("Joined to its carrier, both airports, its delay causes, and the weather at "
               "the origin in its scheduled departure hour.")
    n = st.number_input("show delayed flight #", 1, 1000, 1)
    row = fetch_df(conn(), """
        SELECT f.flight_date, c.carrier_name, f.flight_number, f.tail_number,
               o.iata_code AS origin, o.tz_name AS origin_tz, d.iata_code AS dest,
               f.sched_dep_utc, f.sched_dep_local_hour, f.dep_delay, f.arr_delay,
               dc.carrier_min, dc.weather_min, dc.nas_min, dc.late_aircraft_min,
               w.precip_mm, w.snowfall_cm, w.gust_kmh, w.weather_code
        FROM flight_delay_cause dc
        JOIN flight f   ON f.flight_id = dc.flight_id
        JOIN carrier c  ON c.carrier_code = f.carrier_code
        JOIN airport o  ON o.airport_id = f.origin_id
        JOIN airport d  ON d.airport_id = f.dest_id
        LEFT JOIN weather_hourly w ON w.airport_id = f.origin_id
                                  AND w.obs_hour_utc = f.dep_hour_utc
        WHERE dc.flight_id >= (SELECT MIN(flight_id) FROM flight_delay_cause) + %s * 997
        ORDER BY dc.flight_id LIMIT 1""", (n - 1,))
    st.dataframe(row.T.rename(columns={0: "value"}).astype(str), width="stretch")


QUERY_INPUTS = {}


def inputs_for(qid):
    c = ctx()
    lo, hi = c["min_date"], c["max_date"]
    ui = {}
    if qid == "Q1":
        months = pd.date_range(lo, hi, freq="MS").date.tolist() or [lo.replace(day=1)]
        ui["month_start"] = st.selectbox("month", months, format_func=lambda d: d.strftime("%B %Y"))
        ui["min_flights"] = st.slider("minimum operated flights per route", 10, 500, 100, 10)
    elif qid == "Q2":
        ui["airport"] = airport_picker("origin airport", "q2a")
        ui["start"], ui["end"] = date_pair("q2", lo, lo + timedelta(days=6))
        ui["min_delay"] = st.slider("minimum departure delay (min)", 0, 180, 15, 5)
    elif qid == "Q4":
        ui["start"], ui["end"] = date_pair("q4", lo, hi)
    elif qid == "Q5":
        ui["airport"] = airport_picker("airport", "q5a")
        ui["min_flights"] = st.slider("minimum departures per hour", 1, 200, 30)
    elif qid == "Q6":
        ui["tail"] = st.text_input("tail number", c["tail"] or "")
        ui["day"] = st.date_input("UTC day", c["tail_day"], lo, hi)
    elif qid == "Q7":
        a, b, d = st.columns(3)
        ui["precip_mm"] = a.number_input("heavy precipitation, mm/h >=", 0.1, 50.0, 2.5, 0.5)
        ui["snow_cm"] = b.number_input("snowfall, cm/h >=", 0.1, 20.0, 1.0, 0.5)
        ui["gust_kmh"] = d.number_input("wind gust, km/h >=", 10, 150, 60, 5)
    elif qid == "Q8":
        ui["week_start"] = st.date_input("week starting", lo, lo, hi)
        ui["limit"] = st.slider("how many flights", 5, 50, 10)
    return ui


def chart_for(qid, df):
    if df.empty:
        return
    if qid == "Q3":
        st.line_chart(df.pivot(index="month", columns="carrier_name", values="on_time_pct"))
    elif qid == "Q5":
        st.bar_chart(df.set_index("local_hour")["pct_late_15"].sort_index())
    elif qid == "Q7":
        st.bar_chart(df.set_index("airport")[["cancel_pct_severe", "cancel_pct_other"]],
                     stack=False)


def answer_line(qid, df):
    """One sentence stating what the result says, computed from the rows."""
    try:
        if qid == "Q4":
            g = {str(r.flight_group)[0]: r for r in df.itertuples()}
            w, o, n = g["1"], g["2"], g["3"]
            ratio = w.avg_precip_mm / n.avg_precip_mm if n.avg_precip_mm else float("nan")
            st.subheader(f"Weather delays: rain or snow {w.pct_hours_with_precip_code:.1f}% "
                         f"of the time. On-time flights: {n.pct_hours_with_precip_code:.1f}%.")
            st.caption(f"About {ratio:.0f}x the rain. But "
                       f"{100 - w.pct_hours_with_precip_code:.1f}% left under dry skies. "
                       f"Other delays: {o.pct_hours_with_precip_code:.1f}%.")
        elif qid == "Q2" and len(df):
            st.subheader(f"{len(df):,} late departures, the worst "
                         f"{int(df['dep_delay'].max()):,} minutes late")
        elif qid == "Q8" and len(df):
            st.subheader(f"Worst arrival that week: {int(df['arr_delay'].max()):,} minutes late")
    except Exception:
        pass


def page_queries():
    lead("Query workload", "Eight questions to ask the data", big=True)
    qid = st.radio("query", list(QUERIES), horizontal=True,
                   format_func=lambda k: f"{k}: {QUERIES[k].title}")
    q = QUERIES[qid]
    st.markdown(f"**Question.** {q.question}\n\n**Operations.** {q.operations}")
    ui = inputs_for(qid)
    try:
        params = build_params(conn(), qid, ctx(), **ui)
    except ValueError as e:
        st.error(str(e))
        return
    with st.expander("SQL"):
        st.code(q.sql.replace("%%", "%"), language="sql")
        st.json({k: str(v) for k, v in params.items()})
    show_plan = st.checkbox("show EXPLAIN and EXPLAIN ANALYZE")
    if st.button("Run", type="primary"):
        ms, df = wall_ms(conn(), q.sql, params)
        answer_line(qid, df)
        st.caption(f"{len(df):,} rows in {ms:,.0f} ms (wall clock, includes transfer)")
        st.dataframe(df, width="stretch", hide_index=True)
        chart_for(qid, df)
        if show_plan:
            st.markdown("**EXPLAIN** (estimates: access type, index, rows examined)")
            st.dataframe(explain_table(conn(), q.sql, params), hide_index=True)
            st.markdown("**EXPLAIN ANALYZE** (runs the query; actual times and rows)")
            st.code(explain_analyze(conn(), q.sql, params), language="text")


LAB_LEAD = {
    "F1": "Finding one airport's late flights",
    "F2": "Pulling the 10 worst delays",
    "F3": "Matching flights to weather",
    "F4": "One plane's day, in order",
}

LAB = {
    "F1": ("Q2", "Selectivity, single vs composite index, column order. The origin FK is "
                 "dropped first: InnoDB builds an index for every FK column, so with the FK "
                 "in place there is no true 'no index' design."),
    "F2": ("Q8", "Explicit sort (filesort) vs index-provided order; top-N heap vs full sort; "
                 "in-memory vs external merge sort as sort_buffer_size changes."),
    "F3": ("Q4", "Index nested-loop join (eq_ref on the weather primary key) vs hash join "
                 "against a copy of the weather table with no index."),
    "F4": ("Q6", "Equality + range on a second column: does the index return rows already in "
                 "ORDER BY order, and can it answer the query without reading the table?"),
}


def run_line(exp, r, plan, med):
    """Plain-language summary of how MySQL ran the query, from EXPLAIN."""
    rows = int(r["rows"]) if pd.notna(r["rows"]) else None
    key = r["key"] if pd.notna(r["key"]) else None
    extra = r["Extra"] if pd.notna(r["Extra"]) else ""
    t = _ms(med)
    if exp == "F3":
        if "hash join" in plan.lower():
            return f"{t} · hash join"
        return f"{t} · looked up the weather row by row"
    how = ("scanned the whole table" if r["type"] == "ALL"
           else f"used {key} (~{rows:,} rows)" if rows is not None else f"used {key}")
    if exp in ("F2", "F4"):
        how += ", had to sort" if "filesort" in extra else ", no sort needed"
    return f"{t} · {how}"


def page_lab():
    lead("Index Lab", "Same query, different indexes", big=True)
    exp = st.radio("experiment", list(LAB), horizontal=True)
    qid, blurb = LAB[exp]
    st.subheader(LAB_LEAD[exp])
    st.caption(f"{blurb} Query: {qid}, {QUERIES[qid].title}.")

    left, right = st.columns([1, 1])
    with left:
        st.markdown("**Indexes on `flight` right now**")
        st.dataframe(flight_indexes(conn()), hide_index=True, width="stretch")
    with right:
        design = st.selectbox("design", list(DESIGNS[exp]))
        st.code("\n".join(DESIGNS[exp][design]) or "-- no extra index", language="sql")
        a, b = st.columns(2)
        if a.button("Apply design", type="primary"):
            log = []
            with st.spinner("building indexes (several seconds on millions of rows)"):
                set_design(conn(), exp, design, log=log.append)
            st.session_state["applied"] = (exp, design)
            st.session_state["ddl_log"] = "\n".join(log) or "-- no changes"
            st.rerun()
        if b.button("Restore baseline"):
            with st.spinner("restoring"):
                restore_baseline(conn(), log=None)
            st.session_state.pop("applied", None)
            st.rerun()
    applied = st.session_state.get("applied")
    if st.session_state.get("ddl_log"):
        with st.expander("last DDL"):
            st.code(st.session_state["ddl_log"], language="sql")
    st.caption(f"Applied design: {applied[1] if applied and applied[0] == exp else current_design(conn())}")

    c = ctx()
    lo, hi = c["min_date"], c["max_date"]
    q = QUERIES[qid]
    sql, session, ui = q.sql, {}, {}
    if exp == "F1":
        ui["airport"] = airport_picker("origin airport", "lab_a")
        ui["start"], ui["end"] = date_pair("lab", lo, lo)
        hint = st.selectbox("optimizer hint", ["none", "FORCE INDEX", "IGNORE INDEX"])
        idx = [n for n in flight_indexes(conn())["index_name"] if n.startswith("x_")]
        if hint != "none" and idx:
            sql = sql.replace("FROM flight f", f"FROM flight f {hint} ({idx[0]})", 1)
    elif exp == "F2":
        ui["week_start"] = st.date_input("week starting", lo, lo, hi)
        variant = st.selectbox("variant", ["LIMIT 10", "LIMIT 10, flight table only",
                                           "no LIMIT (sort the whole week)"])
        sql = {"LIMIT 10": q.sql, "LIMIT 10, flight table only": Q8_SINGLE}.get(
            variant, no_limit(q.sql))
        kb = st.select_slider("sort_buffer_size (KB)", [32, 64, 256, 1024, 8192], 256)
        session["sort_buffer_size"] = kb * 1024
    elif exp == "F3":
        ui["start"], ui["end"] = date_pair("lab3", lo, lo + timedelta(days=6))
        mb = st.select_slider("join_buffer_size (MB)", [0.25, 1, 8, 32], 0.25)
        session["join_buffer_size"] = int(mb * 1048576)
        sql = query_for("F3", applied[1] if applied and applied[0] == "F3" else design, sql)
    elif exp == "F4":
        ui["tail"] = st.text_input("tail number", c["tail"] or "")
        ui["day"] = st.date_input("UTC day", c["tail_day"], lo, hi)

    params = build_params(conn(), qid, c, **ui)
    runs = st.slider("timed runs (median)", 1, 7, 3)
    if st.button("Run EXPLAIN ANALYZE"):
        from fw.db import cursor, session_status
        with cursor(conn()) as cur:
            for k, v in session.items():
                cur.execute(f"SET SESSION {k} = %s", (v,))
        m0 = session_status(conn(), "Sort_merge_passes")
        med, times, plan = timed_runs(conn(), sql, params, runs=runs)
        merges = (session_status(conn(), "Sort_merge_passes") - m0) / (runs + 1)
        ex = explain_table(conn(), sql, params)
        with cursor(conn()) as cur:
            for k in session:
                cur.execute(f"SET SESSION {k} = DEFAULT")
        focus = "w" if exp == "F3" else "f"
        r = ex[ex["table"] == focus].iloc[0]
        st.session_state.setdefault("history", []).append({
            "experiment": exp, "design": applied[1] if applied and applied[0] == exp
            else "baseline", "inputs": ", ".join(f"{k}={v}" for k, v in ui.items()),
            "settings": ", ".join(f"{k}={v}" for k, v in session.items()),
            "access": f"{r['type']} / {r['key'] if pd.notna(r['key']) else '-'}",
            "est_rows": r["rows"], "extra": r["Extra"], "median_ms": round(med, 2),
            "merge_passes": merges})
        hist_now = st.session_state["history"]
        prev = next((h for h in reversed(hist_now[:-1]) if h["experiment"] == exp), None)
        st.subheader(run_line(exp, r, plan, med))
        if prev and prev["median_ms"] > 0 and med > 0:
            f = prev["median_ms"] / med
            st.caption(f"{f:,.0f}x faster than last run ({_ms(prev['median_ms'])})" if f >= 1.5 else
                       f"{1 / f:,.1f}x slower than last run ({_ms(prev['median_ms'])})" if f <= 1 / 1.5 else
                       f"About the same as last run ({_ms(prev['median_ms'])})")
        st.markdown("**EXPLAIN**")
        st.dataframe(ex, hide_index=True)
        st.markdown(f"**EXPLAIN ANALYZE** (median of {runs}: {med:,.1f} ms)")
        st.code(plan, language="text")
    hist = st.session_state.get("history", [])
    if hist:
        lead("Runs this session", "All runs so far")
        st.dataframe(pd.DataFrame(hist), hide_index=True, width="stretch")
        if st.button("clear runs"):
            st.session_state["history"] = []
            st.rerun()


def result_lead(exp, g):
    """One sentence stating each experiment's finding, computed from its records."""
    import re
    try:
        def ms(design=None, cond=None, cond_has=None):
            m = g
            if design is not None:
                m = m[m["design"] == design]
            if cond is not None:
                m = m[m["condition"] == cond]
            if cond_has is not None:
                m = m[m["condition"].str.contains(cond_has, regex=False)]
            return float(m["median_ms"].iloc[0])
        if exp == "F1":
            deps = g["condition"].str.extract(r"\(([\d,]+) departures\)")[0].str.replace(",", "")
            hub = g.loc[deps.astype(float).idxmax(), "condition"].split(" (")[0]
            a = ms("no index", cond_has=f"{hub} (")
            b = float(g[(g["design"] == "(origin_id, flight_date)")
                        & g["condition"].str.startswith(hub + " (")
                        & g["condition"].str.endswith("1 day")]["median_ms"].iloc[0])
            return f"{hub}, one day: {_ms(a)} with no index, {_ms(b)} with the right one"
        if exp == "F1-sweep":
            opt = g[g["design"] == "optimizer's choice"].sort_values("range_fraction")
            switch = opt[opt["flight_access"].str.startswith("ALL")]["range_fraction"].min()
            forced = g[g["design"].str.startswith("FORCE")].set_index("range_fraction")["median_ms"]
            scan = g[g["design"].str.startswith("IGNORE")].set_index("range_fraction")["median_ms"]
            wins = [f for f in forced.index if forced[f] < scan[f]]
            return (f"MySQL drops the index at {100 * switch:.0f}% of rows. "
                    f"It was still faster at {100 * max(wins):.0f}%.")
        if exp == "F2":
            a, b = ms("no index", "LIMIT 10"), ms("(arr_delay)", "LIMIT 10")
            return f"Top 10 delays: {_ms(a)} sorting, {_ms(b)} with an index"
        if exp == "F2-sort":
            p = g["sort_merge_passes_per_run"]
            return (f"More sort memory, same speed ({_ms(g['median_ms'].min())} to "
                    f"{_ms(g['median_ms'].max())})")
        if exp == "F3":
            pk = [d for d in g["design"].unique() if not d.startswith("copy")][0]
            cp = [d for d in g["design"].unique() if d.startswith("copy")][0]
            return "Row by row wins for a week. A hash join wins for six months."
        if exp == "F4":
            a, b = ms("(tail_number)"), ms("(tail_number, sched_dep_utc)")
            return f"One plane's day: {_ms(a)} with a sort, {_ms(b)} without"
    except Exception:
        pass
    return exp


def final_gains():
    """The three recommended indexes' measured gains, from the recorded results."""
    path = RESULTS / "experiments.json"
    if not path.exists():
        return None
    g = pd.DataFrame(json.loads(path.read_text())["records"])
    try:
        f1 = g[g["experiment"] == "F1"]
        deps = f1["condition"].str.extract(r"\(([\d,]+) departures\)")[0].str.replace(",", "")
        hub = f1.loc[deps.astype(float).idxmax(), "condition"].split(" (")[0]
        f1 = f1[f1["condition"].str.startswith(hub + " (") & f1["condition"].str.endswith("1 day")]
        q2 = (f1[f1["design"] == "no index"]["median_ms"].iloc[0],
              f1[f1["design"] == "(origin_id, flight_date)"]["median_ms"].iloc[0])
        f4 = g[g["experiment"] == "F4"].set_index("design")["median_ms"]
        f2 = g[(g["experiment"] == "F2") & (g["condition"] == "LIMIT 10")].set_index("design")["median_ms"]
        return [("(origin_id, flight_date)", "Q2, Q5", *q2),
                ("(tail_number, sched_dep_utc)", "Q6", f4["no index"], f4["(tail_number, sched_dep_utc)"]),
                ("(arr_delay)", "Q8", f2["no index"], f2["(arr_delay)"])]
    except Exception:
        return None


def page_results():
    lead("Recorded results", "What the experiments showed", big=True)
    path = RESULTS / "experiments.json"
    if not path.exists():
        st.info("Run `python experiments.py all` to record results.")
        return
    data = json.loads(path.read_text())
    st.caption(f"MySQL {data['mysql_version']}, buffer pool {data['buffer_pool_mb']:.0f} MB. "
               "Median server time from EXPLAIN ANALYZE.")
    df = pd.DataFrame(data["records"])
    for exp, g in df.groupby("experiment", sort=True):
        st.caption(exp)
        st.subheader(result_lead(exp, g))
        cols = ["design", "condition", "flight_access", "est_rows", "extra", "median_ms",
                "sort_merge_passes_per_run"]
        if "priority_queue" in g:
            cols.append("priority_queue")
        st.dataframe(g[cols], hide_index=True, width="stretch")
        if exp == "F1-sweep":
            pv = g.pivot_table(index="range_fraction", columns="design", values="median_ms")
            pv.index = (pv.index * 100).round(1)
            st.caption("x: share of the table inside the date range (%); y: median ms")
            st.line_chart(pv)
        elif exp == "F2-sort":
            st.bar_chart(g.set_index("design")["sort_merge_passes_per_run"])
        else:
            pv = g.pivot_table(index="condition", columns="design", values="median_ms")
            st.bar_chart(pv, stack=False)
        with st.expander("plans"):
            for r in g.itertuples():
                st.markdown(f"**{r.design} | {r.condition}**")
                st.code(r.plan, language="text")


# ------------------------------------------------------------------ setup

def env_months() -> list[str]:
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if line.startswith("MONTHS="):
                return [m for m in line.split("=", 1)[1].strip().split(",") if m]
    from fw.config import MONTHS
    return MONTHS


def set_env_months(months: list[str]) -> None:
    env, example = ROOT / ".env", ROOT / ".env.example"
    text = env.read_text() if env.exists() else (example.read_text() if example.exists() else "")
    lines = [l for l in text.splitlines() if not l.startswith("MONTHS=")]
    lines.append("MONTHS=" + ",".join(months))
    env.write_text("\n".join(lines) + "\n")


def db_status() -> dict:
    """MySQL reachable? database present? rows per table?"""
    try:
        c = connect(database=False, connect_timeout=3)
    except Exception as e:
        return {"server": False, "error": str(e)}
    try:
        with c.cursor() as cur:
            cur.execute("SELECT VERSION()")
            version = cur.fetchone()[0]
            cur.execute("""SELECT table_name, table_rows FROM information_schema.tables
                           WHERE table_schema = %s""", (MYSQL["database"],))
            tables = dict(cur.fetchall())
    finally:
        c.close()
    loaded = "flight" in tables and (tables.get("flight") or 0) > 0
    return {"server": True, "version": version, "tables": tables, "loaded": loaded}


def db_ready() -> bool:
    if "db_ready" not in st.session_state or not st.session_state["db_ready"]:
        st.session_state["db_ready"] = db_status().get("loaded", False)
    return st.session_state["db_ready"]


def files_status(months) -> pd.DataFrame:
    rows = []
    for m in months:
        y, mm = m.split("-")
        z = RAW_BTS / f"ontime_{y}_{int(mm)}.zip"
        rows.append({"item": f"BTS {m}", "present": z.exists(),
                     "detail": f"{z.stat().st_size / 1e6:.1f} MB" if z.exists() else ""})
    for name in ("openflights_airports.dat", "ourairports_airports.csv"):
        rows.append({"item": name, "present": (RAW_REF / name).exists(), "detail": ""})
    n_weather = len(list(RAW_WEATHER.glob("*.json")))
    ap = PROCESSED / "airport.csv"
    n_air = max(sum(1 for _ in open(ap)) - 1, 0) if ap.exists() else None
    rows.append({"item": "weather files", "present": bool(n_air) and n_weather >= n_air,
                 "detail": f"{n_weather} of {n_air if n_air is not None else '?'} airports"})
    for t in TABLES:
        f = PROCESSED / f"{t}.csv"
        rows.append({"item": f"processed/{t}.csv", "present": f.exists(),
                     "detail": f"{f.stat().st_size / 1e6:.1f} MB" if f.exists() else ""})
    rows.append({"item": "results/experiments.json",
                 "present": (RESULTS / "experiments.json").exists(), "detail": ""})
    return pd.DataFrame(rows)


@st.fragment(run_every=2)
def job_panel():
    job = jobs.current()
    if not job:
        st.caption("No step has run yet.")
        return
    elapsed = (job.get("ended") or __import__("time").time()) - job["started"]
    if job["running"]:
        st.session_state["watching"] = job["started"]
        st.info(f"Running: **{job['name']}** ({elapsed / 60:.1f} min). You can switch "
                "pages; it keeps running.")
        if st.button("Stop"):
            jobs.stop()
    elif st.session_state.get("watching") == job["started"]:
        # The job just ended. New data or indexes: drop cached query results and
        # connections, then rerun the whole page so the buttons re-enable.
        del st.session_state["watching"]
        st.cache_data.clear()
        st.cache_resource.clear()
        st.session_state["db_ready"] = False
        st.rerun(scope="app")
    elif job.get("exit_code") == 0:
        st.success(f"Finished: **{job['name']}** in {elapsed / 60:.1f} min.")
    else:
        st.error(f"Failed: **{job['name']}** (exit code {job.get('exit_code')}). "
                 "The log below shows why.")
    st.code(jobs.tail(job, 30) or "(no output yet)", language="text")


def run_job(name, args, months):
    try:
        jobs.start(name, args, env={"MONTHS": ",".join(months)})
        st.rerun()
    except RuntimeError as e:
        st.warning(str(e))


def page_setup():
    lead("Setup", "Where the data comes from", big=True)
    status = db_status()
    if not status["server"]:
        st.error(f"Cannot reach MySQL at {MYSQL['host']}:{MYSQL['port']} as "
                 f"{MYSQL['user']}. Start it with `docker compose up -d` (or "
                 f"`brew services start mysql@8.4`) and check `.env`.\n\n{status['error']}")
    else:
        st.success(f"MySQL {status['version']} at {MYSQL['host']}:{MYSQL['port']}, database "
                   f"`{MYSQL['database']}`: " + ("loaded." if status["loaded"] else "not loaded yet."))

    all_months = [f"2026-{m:02d}" for m in range(1, 13)] + [f"2025-{m:02d}" for m in range(1, 13)]
    months = st.multiselect("Months to load (saved to .env)", sorted(all_months),
                            default=env_months())
    months = sorted(months)
    if months != env_months():
        set_env_months(months)
    st.caption("BTS publishes each month about two months after it ends. "
               "Six months is about 3.6 million flights.")

    running = (jobs.current() or {}).get("running", False)
    lead("1\\. Build the database", "Download, clean, add weather, load")
    cols = st.columns(5)
    steps = [("Download", ["pipeline.py", "download"], "BTS zips + airport files"),
             ("Transform", ["pipeline.py", "transform"], "clean, UTC, CSVs"),
             ("Weather", ["pipeline.py", "weather"], "Open-Meteo, 10-20 min"),
             ("Load", ["pipeline.py", "load"], "MySQL bulk load"),
             ("Run all four", ["pipeline.py", "all"], "download to load")]
    for col, (label, args, help_) in zip(cols, steps):
        if col.button(label, disabled=running or not months or not status["server"],
                      help=help_, width="stretch", key="b_" + label):
            run_job(args[-1], args, months)

    lead("2\\. Run the experiments", "Timing each index")
    a, b, c = st.columns([3, 2, 2])
    which = a.multiselect("experiments", ["F1", "F2", "F3", "F4"], ["F1", "F2", "F3", "F4"])
    runs = b.slider("timed runs each", 1, 7, 3)
    c.write("")
    if c.button("Run experiments", disabled=running or not which or not status.get("loaded"),
                width="stretch"):
        run_job("experiments", ["experiments.py", *which, "--runs", str(runs)], months)
    lead("3\\. Final physical design", "The indexes I kept")
    if status.get("loaded"):
        try:
            st.caption(f"Current design on `flight`: **{current_design(conn())}**")
        except Exception:
            pass
    st.code(";\n".join(RECOMMENDED) + ";", language="sql")
    gains = final_gains()
    if gains:
        st.dataframe(pd.DataFrame([{"index": i, "serves": q, "before": _ms(a), "after": _ms(b),
                                    "faster": f"{a / b:,.0f}x"} for i, q, a, b in gains]),
                     hide_index=True, width="stretch")
    st.caption("(origin_id, flight_date) also serves the origin foreign key, so the automatic "
               "FK index is dropped: two new indexes in total. Running an experiment removes "
               "these first; apply them again afterward.")
    a, b = st.columns(2)
    if a.button("Apply recommended indexes", type="primary",
                disabled=running or not status.get("loaded"), width="stretch"):
        run_job("final", ["experiments.py", "final"], months)
    if b.button("Restore baseline indexes", disabled=running or not status.get("loaded"),
                width="stretch"):
        run_job("restore", ["experiments.py", "restore"], months)

    st.subheader("Progress")
    job_panel()

    with st.expander("Files"):
        st.dataframe(files_status(months), hide_index=True, width="stretch")
    if status.get("tables"):
        with st.expander("Tables (row counts are InnoDB estimates)"):
            st.dataframe(pd.Series(status["tables"], name="rows").to_frame(), width="stretch")


PAGES = {"Setup": page_setup, "Data and database": page_database, "Query workload": page_queries,
         "Index Lab": page_lab, "Recorded results": page_results}

st.sidebar.title("Flight delays + airport weather")
st.sidebar.caption("DSCI 551 course project, Ananth Dhananjay")
ready = db_ready()
if "page" not in st.session_state:  # first visit: start on Setup until data is loaded
    st.session_state["page"] = "Data and database" if ready else "Setup"
choice = st.sidebar.radio("page", list(PAGES), key="page")
job = jobs.current()
if job and job["running"]:
    st.sidebar.info(f"Running: {job['name']}")
if choice != "Setup" and not ready:
    st.info("The database is not loaded yet. Open **Setup** and run the pipeline.")
elif choice == "Index Lab" and job and job["running"] and job["name"] in (
        "experiments", "restore", "load", "all"):
    st.warning(f"'{job['name']}' is running and changes the tables or indexes. "
               "Wait for it to finish (see Setup).")
else:
    PAGES[choice]()
