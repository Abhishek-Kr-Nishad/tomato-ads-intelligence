"""Dataset ingestion, automatic download bootstrap, and raw file verification."""

from __future__ import annotations

import os
import zipfile
from pathlib import Path
from typing import Dict, List

import pandas as pd
import requests

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
DEFAULT_DATASET_URL = os.getenv(
    "TOMATO_DATASET_URL",
    "https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832535136-tomato_ads_v1.zip",
)

EXPECTED_CSV_FILES: List[str] = [
    "orders.csv",
    "ad_clicks.csv",
    "ad_impressions.csv",
    "campaigns.csv",
    "restaurants.csv",
    "sessions.csv",
    "calendar.csv",
]


def ensure_raw_data(raw_dir: Path = RAW_DIR, url: str = DEFAULT_DATASET_URL) -> Path:
    """Ensure all expected raw CSV files exist in `data/raw/`, downloading if absent."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    missing = [f for f in EXPECTED_CSV_FILES if not (raw_dir / f).exists()]
    if not missing:
        return raw_dir

    # Check if raw CSVs were placed at repository root locally
    root_present = [f for f in missing if (PROJECT_ROOT / f).exists()]
    if len(root_present) == len(missing):
        import shutil
        for f in missing:
            shutil.copy2(PROJECT_ROOT / f, raw_dir / f)
        return raw_dir

    zip_path = raw_dir / "tomato_ads_v1.zip"
    if not zip_path.exists():
        resp = requests.get(url, stream=True, timeout=180)
        resp.raise_for_status()
        with open(zip_path, "wb") as fh:
            for chunk in resp.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    fh.write(chunk)

    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(raw_dir)

    still_missing = [f for f in EXPECTED_CSV_FILES if not (raw_dir / f).exists()]
    if still_missing:
        raise FileNotFoundError(
            f"Dataset extraction incomplete; missing files in {raw_dir}: {still_missing}"
        )
    return raw_dir


def profile_raw_files(raw_dir: Path = RAW_DIR) -> Dict[str, dict]:
    """Profile all raw CSV files: row counts, columns, dtypes, nulls, and duplicates."""
    ensure_raw_data(raw_dir)
    profiles: Dict[str, dict] = {}
    total_rows = 0
    for fname in EXPECTED_CSV_FILES:
        fpath = raw_dir / fname
        df = pd.read_csv(fpath, low_memory=False)
        n_rows = int(len(df))
        total_rows += n_rows
        profiles[fname] = {
            "filename": fname,
            "size_bytes": int(fpath.stat().st_size),
            "row_count": n_rows,
            "column_count": int(df.shape[1]),
            "columns": {col: str(dtype) for col, dtype in df.dtypes.items()},
            "null_counts": {col: int(df[col].isna().sum()) for col in df.columns},
            "exact_duplicate_rows": int(df.duplicated().sum()),
        }
    profiles["_summary"] = {
        "file_count": len(EXPECTED_CSV_FILES),
        "total_raw_rows": total_rows,
    }
    return profiles
