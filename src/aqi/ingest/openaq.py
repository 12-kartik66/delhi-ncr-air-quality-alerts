"""Read past PM2.5 measurements from the public OpenAQ archive on AWS S3."""

import gzip
import os
import re
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import httpx
import pandas as pd

ARCHIVE_URL = "https://openaq-data-archive.s3.amazonaws.com"
CACHE_DIR = Path("data/openaq")
IST = "Asia/Kolkata"
WORKERS = 16


@dataclass(frozen=True)
class Candidate:
    id: int  # OpenAQ location ID
    name: str
    city: str


CANDIDATES = [
    Candidate(8118, "US Embassy", "Delhi"),
    Candidate(5626, "DTU", "Delhi"),
    Candidate(6929, "Dhyan Chand Stadium", "Delhi"),
    Candidate(6931, "Dwarka Sector 8", "Delhi"),
    Candidate(6938, "Vivek Vihar", "Delhi"),
    Candidate(8235, "Jahangirpuri", "Delhi"),
    Candidate(8365, "Nehru Nagar", "Delhi"),
    Candidate(10488, "Najafgarh", "Delhi"),
    Candidate(6978, "Knowledge Park III", "Greater Noida"),
    Candidate(6980, "Sector 1", "Noida"),
    Candidate(6986, "Knowledge Park V", "Greater Noida"),
    Candidate(5665, "Vasundhara", "Ghaziabad"),
    Candidate(7005, "Loni", "Ghaziabad"),
    Candidate(10919, "Sanjay Nagar", "Ghaziabad"),
    Candidate(10825, "Sector 51", "Gurugram"),
    Candidate(10900, "Teri Gram", "Gurugram"),
    Candidate(10921, "Gwal Pahari", "Gurugram"),
    Candidate(6972, "Nathu Colony, Ballabgarh", "Faridabad"),
    Candidate(10908, "Sector 11", "Faridabad"),
]


@dataclass(frozen=True)
class Station(Candidate):
    lat: float
    lon: float


# Chosen from reports/coverage.md. Sector 11 is an agreed exception to the 70% rule.
STATIONS = [
    Station(8118, "US Embassy", "Delhi", 28.63576, 77.22445),
    Station(8365, "Nehru Nagar", "Delhi", 28.56789, 77.250515),
    Station(5626, "DTU", "Delhi", 28.75005, 77.111262),
    Station(6931, "Dwarka Sector 8", "Delhi", 28.571027, 77.071901),
    Station(6986, "Knowledge Park V", "Greater Noida", 28.557054, 77.453663),
    Station(6980, "Sector 1", "Noida", 28.589247, 77.321962),
    Station(10919, "Sanjay Nagar", "Ghaziabad", 28.685382, 77.453839),
    Station(5665, "Vasundhara", "Ghaziabad", 28.660335, 77.357256),
    Station(10921, "Gwal Pahari", "Gurugram", 28.422681, 77.148944),
    Station(10908, "Sector 11", "Faridabad", 28.376058, 77.315741),
]


def make_client() -> httpx.Client:
    return httpx.Client(timeout=10, limits=httpx.Limits(max_connections=WORKERS))


def fetch(client: httpx.Client, url: str, attempts: int = 5) -> bytes:
    """Download a URL, retrying network and server errors. Raise if it still fails.

    A failed download must never look like missing data, so we never return nothing.
    """
    for attempt in range(attempts):
        try:
            response = client.get(url)
            if response.status_code == 429:  # too many requests: wait as long as we are told
                time.sleep(min(60, int(response.headers.get("x-ratelimit-reset", 60))))
                continue
            if response.status_code < 500:
                response.raise_for_status()
                return response.content
        except httpx.TransportError:
            pass
        time.sleep(0.5 * 2**attempt)
    raise RuntimeError(f"Gave up after {attempts} attempts: {url}")


def key_date(key: str) -> date:
    """'.../location-235-20251229.csv.gz' -> 2025-12-29"""
    return date.fromisoformat(re.search(r"-(\d{8})\.csv\.gz$", key)[1])


def parse_listing(xml: str) -> list[str]:
    if "<IsTruncated>true" in xml:
        raise RuntimeError("Archive listing was cut short; some files would be missed")
    return re.findall(r"<Key>([^<]+\.csv\.gz)</Key>", xml)


def list_files(client: httpx.Client, station_ids: Iterable[int], start: date) -> dict[int, list]:
    """List each station's daily files from `start` onwards."""
    jobs = [(i, year) for i in station_ids for year in range(start.year, date.today().year + 1)]

    def one(job: tuple[int, int]) -> list[str]:
        prefix = f"records/csv.gz/locationid={job[0]}/year={job[1]}/"
        return parse_listing(fetch(client, f"{ARCHIVE_URL}/?list-type=2&prefix={prefix}").decode())

    files: dict[int, list[str]] = {i: [] for i, _ in jobs}
    with ThreadPoolExecutor(WORKERS) as pool:
        for (station_id, _), keys in zip(jobs, pool.map(one, jobs), strict=True):
            files[station_id] += [k for k in keys if key_date(k) >= start]
    return files


def download(client: httpx.Client, keys: Iterable[str], cache: Path = CACHE_DIR) -> int:
    """Download files that are not cached yet. Safe to stop and run again."""
    todo = [k for k in keys if not (cache / Path(k).name).exists()]

    def one(key: str) -> None:
        target = cache / Path(key).name
        partial = target.with_suffix(".part")
        partial.write_bytes(fetch(client, f"{ARCHIVE_URL}/{key}"))
        os.replace(partial, target)  # a half-written file never looks complete

    cache.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(WORKERS) as pool:
        for done, _ in enumerate(pool.map(one, todo), 1):
            if done % 1000 == 0:
                print(f"  downloaded {done}/{len(todo)}", flush=True)
    return len(todo)


def parse_measurements(text: str) -> pd.DataFrame:
    """Return PM2.5 rows from one daily CSV as `period_end` (UTC) and `raw_value`."""
    rows = [line.replace('"', "").split(",") for line in text.splitlines()[1:]]
    # Count from the right: a station name may contain a comma.
    pm25 = [(r[-6], r[-1]) for r in rows if len(r) >= 9 and r[-3] == "pm25"]
    frame = pd.DataFrame(pm25, columns=["period_end", "raw_value"])
    frame["period_end"] = pd.to_datetime(frame["period_end"], utc=True)
    frame["raw_value"] = pd.to_numeric(frame["raw_value"], errors="coerce")
    return frame


def read_station(keys: Iterable[str], cache: Path = CACHE_DIR) -> pd.DataFrame:
    """Read a station's cached files into one table without repeated timestamps."""
    header, lines = "header", []
    for key in keys:
        text = gzip.decompress((cache / Path(key).name).read_bytes()).decode("utf-8")
        lines += [line for line in text.splitlines()[1:] if "pm25" in line]
    frame = parse_measurements("\n".join([header, *lines]))
    return frame.drop_duplicates("period_end", keep="last").sort_values("period_end")


def to_hourly(measurements: pd.DataFrame) -> pd.Series:
    """Average valid readings into hours, indexed by the hour's START in Indian time.

    A timestamp marks the end of its period, so a reading stamped 01:00 belongs to the
    hour 00:00-01:00, and one stamped 00:00 belongs to the previous day.
    """
    valid = measurements[measurements["raw_value"] >= 0]
    inside = valid["period_end"].dt.tz_convert(IST) - pd.Timedelta(seconds=1)
    return valid["raw_value"].groupby(inside.dt.floor("h").rename("hour_start")).mean()
