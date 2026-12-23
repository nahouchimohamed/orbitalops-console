"""Download the hand-labelled part of Sen1Floods11 (about 1.7 GB)."""

import argparse
import csv
import io
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

BASE_URL = "https://storage.googleapis.com/sen1floods11/v1.1"
SPLITS = ("train", "valid", "test", "bolivia")
FOLDERS = ("S1Hand", "S2Hand", "LabelHand")


def parse_split(text: str) -> list[str]:
    """Return chip ids such as Ghana_103272 from an official split file."""
    rows = csv.reader(io.StringIO(text))
    return [row[0].removesuffix("_S1Hand.tif") for row in rows if row and "_S1Hand" in row[0]]


def fetch(client: httpx.Client, url: str, target: Path, attempts: int = 6) -> None:
    """Download one file. An interrupted transfer is retried and never leaves a partial file."""
    if target.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(target.suffix + ".part")
    for attempt in range(1, attempts + 1):
        try:
            with client.stream("GET", url) as response:
                response.raise_for_status()
                with partial.open("wb") as out:
                    for block in response.iter_bytes():
                        out.write(block)
            partial.replace(target)
            return
        except httpx.TransportError:
            if attempt == attempts:
                raise
            time.sleep(2 ** (attempt - 1))


def download(root: Path, workers: int = 12) -> None:
    transport = httpx.HTTPTransport(retries=3)
    with httpx.Client(timeout=120, transport=transport) as client:
        chips: list[str] = []
        for split in SPLITS:
            target = root / "splits" / f"{split}.csv"
            fetch(client, f"{BASE_URL}/splits/flood_handlabeled/flood_{split}_data.csv", target)
            chips += parse_split(target.read_text())

        jobs = [
            (
                f"{BASE_URL}/data/flood_events/HandLabeled/{folder}/{chip}_{folder}.tif",
                root / folder / f"{chip}_{folder}.tif",
            )
            for chip in chips
            for folder in FOLDERS
        ]
        with ThreadPoolExecutor(workers) as pool:
            for done, _ in enumerate(pool.map(lambda job: fetch(client, *job), jobs), start=1):
                if done % 200 == 0 or done == len(jobs):
                    print(f"{done}/{len(jobs)} files", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("data/sen1floods11"))
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()
    download(args.root, args.workers)
