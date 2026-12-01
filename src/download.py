"""Fetch the raw dataset from Kaggle into data/raw/student_depression_dataset.csv.

Auth: KAGGLE_API_TOKEN (set on the runners via infra/.env) or ~/.kaggle/access_token.
Source: KAGGLE_DATASET (default hopesb/student-depression-dataset).
"""
import os
import shutil
import tempfile
from pathlib import Path

import kagglehub

DATASET = os.environ.get("KAGGLE_DATASET", "hopesb/student-depression-dataset")
RAW_DIR = Path("data/raw")
TARGET = RAW_DIR / "student_depression_dataset.csv"


def pick_csv(files: list[Path]) -> Path:
    """The dataset ships a single CSV; refuse to guess if that ever changes."""
    csvs = [f for f in files if f.suffix.lower() == ".csv"]
    if len(csvs) != 1:
        raise SystemExit(f"expected exactly one CSV in {DATASET}, found: {[f.name for f in files]}")
    return csvs[0]


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(kagglehub.dataset_download(DATASET, output_dir=tmp, force_download=True))
        src = pick_csv(sorted(p for p in path.rglob("*") if p.is_file()))
        if RAW_DIR.exists():
            shutil.rmtree(RAW_DIR)
        RAW_DIR.mkdir(parents=True)
        shutil.copyfile(src, TARGET)
    print(f"{DATASET} -> {TARGET} ({TARGET.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
