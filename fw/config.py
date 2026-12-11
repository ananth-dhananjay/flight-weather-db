"""Project settings. Values come from environment variables or a .env file."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RAW = DATA / "raw"
RAW_BTS = RAW / "bts"
RAW_WEATHER = RAW / "weather"
RAW_REF = RAW / "reference"
PROCESSED = DATA / "processed"
RESULTS = ROOT / "results"
SQL_DIR = ROOT / "sql"


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(ROOT / ".env")

MYSQL = {
    "host": os.environ.get("MYSQL_HOST", "127.0.0.1"),
    "port": int(os.environ.get("MYSQL_PORT", "3306")),
    "user": os.environ.get("MYSQL_USER", "root"),
    "password": os.environ.get("MYSQL_PASSWORD", "flightdb"),
    "database": os.environ.get("MYSQL_DATABASE", "flightdb"),
}

# Months to load, as "YYYY-MM". The proposal covers January through June 2026.
MONTHS = [m.strip() for m in os.environ.get(
    "MONTHS", "2026-01,2026-02,2026-03,2026-04,2026-05,2026-06").split(",") if m.strip()]

# Hourly weather variables requested from Open-Meteo (7 variables, under the
# 10-variable threshold at which a request counts as more than one call).
WEATHER_VARS = [
    "temperature_2m", "precipitation", "snowfall", "wind_speed_10m",
    "wind_gusts_10m", "cloud_cover_low", "weather_code",
]

for d in (RAW_BTS, RAW_WEATHER, RAW_REF, PROCESSED, RESULTS):
    d.mkdir(parents=True, exist_ok=True)
