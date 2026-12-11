"""Acquisition -> transformation -> loading pipeline.

    python pipeline.py all          # every step, in order
    python pipeline.py download     # BTS months + airport/carrier reference files
    python pipeline.py transform    # flights, airports, carriers -> data/processed/*.csv
    python pipeline.py weather      # Open-Meteo hourly weather for every airport
    python pipeline.py load         # create schema in MySQL and bulk-load the CSVs

Months come from MONTHS in .env (default 2026-01 through 2026-06).
"""
import argparse
import json
import time

import pandas as pd

from fw import download, load, transform
from fw.config import MONTHS, PROCESSED


def step_download(_):
    print("[download] BTS on-time performance")
    download.download_bts(MONTHS)
    print("[download] reference data")
    download.download_reference()


def step_transform(_):
    print("[transform] flights, airports, carriers")
    report = transform.transform_flights(MONTHS)
    load.write_report({"transform": report})


def step_weather(args):
    airports = pd.read_csv(PROCESSED / "airport.csv")
    start, end = transform.weather_range(MONTHS)
    print("[weather] Open-Meteo historical archive")
    download.download_weather(airports, start, end, pause=args.pause)
    path = PROCESSED / "load_report.json"
    report = json.loads(path.read_text()).get("transform", {}) if path.exists() else {}
    report = transform.transform_weather(report)
    load.write_report({"transform": report})


def step_load(_):
    print("[load] MySQL")
    t0 = time.perf_counter()
    report = load.load_all()
    report["total_load_seconds"] = round(time.perf_counter() - t0, 1)
    load.write_report({"load": report})
    print(pd.DataFrame(report["tables"]).to_string(index=False))


STEPS = {"download": step_download, "transform": step_transform,
         "weather": step_weather, "load": step_load}


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=[*STEPS, "all"])
    ap.add_argument("--pause", type=float, default=1.0,
                    help="seconds between Open-Meteo requests (default 1.0)")
    args = ap.parse_args()
    for name in (STEPS if args.step == "all" else [args.step]):
        STEPS[name](args)


if __name__ == "__main__":
    main()
