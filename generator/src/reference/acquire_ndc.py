"""Acquire the FDA NDC Directory reference files.

Downloads the NDC Database File (ndctext.zip) from the FDA, extracts
product.txt and package.txt, and places them in data/raw/.

Usage:
    python acquire_ndc.py [--force]
"""

import argparse
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

NDC_URL = "https://www.accessdata.fda.gov/cder/ndctext.zip"
EXPECTED_FILES = ("product.txt", "package.txt")

REPO_ROOT = Path(__file__).resolve().parents[3]
RAW_DIR = REPO_ROOT / "data" / "raw"


def download(url: str, dest: Path) -> None:
    print(f"Downloading {url} ...")
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request) as response, dest.open("wb") as out:
        shutil.copyfileobj(response, out)
    print(f"  -> {dest} ({dest.stat().st_size / 1e6:.1f} MB)")


def extract(zip_path: Path, out_dir: Path) -> None:
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        for expected in EXPECTED_FILES:
            if expected not in names:
                sys.exit(f"error: {expected} not found in archive (contains: {names})")
        for expected in EXPECTED_FILES:
            zf.extract(expected, out_dir)
            size = (out_dir / expected).stat().st_size
            print(f"  extracted {expected} ({size / 1e6:.1f} MB)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--force",
        action="store_true",
        help="re-download even if product.txt and package.txt already exist",
    )
    args = parser.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)

    existing = [f for f in EXPECTED_FILES if (RAW_DIR / f).exists()]
    if len(existing) == len(EXPECTED_FILES) and not args.force:
        print(f"NDC files already present in {RAW_DIR} — use --force to re-download.")
        return

    with tempfile.TemporaryDirectory() as tmp:
        zip_path = Path(tmp) / "ndctext.zip"
        download(NDC_URL, zip_path)
        extract(zip_path, RAW_DIR)

    print("Done.")


if __name__ == "__main__":
    main()
