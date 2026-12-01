"""Shared fixtures: synthetic data with the real dataset's schema, and a runner that
executes the pipeline scripts as DVC/Nextflow do (subprocess, cwd = workdir)."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"

# Variables that would leak the developer's / CI's context into the scripts under test.
_SCRUB = ("MLFLOW_", "GITHUB_", "LOKI_", "KAGGLE_", "TEAM_NAME", "DATASET_VERSION")


def make_raw(n: int = 400, seed: int = 0) -> pd.DataFrame:
    """Synthetic stand-in for student_depression_dataset.csv (same columns and value formats)."""
    rng = np.random.default_rng(seed)

    def pick(xs):
        return rng.choice(xs, n)

    df = pd.DataFrame({
        "id": np.arange(n),
        "Gender": pick(["Male", "Female"]),
        "Age": rng.integers(18, 35, n).astype(float),
        "City": pick(["Delhi", "Pune", "Kolkata", "Agra"]),
        "Profession": pick(["Student", "Architect"]),
        "Academic Pressure": rng.integers(0, 6, n).astype(float),
        "Work Pressure": rng.integers(0, 3, n).astype(float),
        "CGPA": rng.uniform(5, 10, n).round(2),
        "Study Satisfaction": rng.integers(0, 6, n).astype(float),
        "Job Satisfaction": rng.integers(0, 3, n).astype(float),
        "Sleep Duration": pick(["'Less than 5 hours'", "'5-6 hours'", "'7-8 hours'",
                                "'More than 8 hours'", "Others"]),
        "Dietary Habits": pick(["Healthy", "Moderate", "Unhealthy"]),
        "Degree": pick(["B.Tech", "BSc", "MSc", "Class 12"]),
        "Have you ever had suicidal thoughts ?": pick(["Yes", "No"]),
        "Work/Study Hours": rng.integers(0, 12, n).astype(float),
        "Financial Stress": rng.integers(1, 6, n).astype(float),
        "Family History of Mental Illness": pick(["Yes", "No"]),
    })
    logit = (0.8 * df["Academic Pressure"]
             + 1.5 * (df["Have you ever had suicidal thoughts ?"] == "Yes")
             + 0.4 * df["Financial Stress"] - 4.5)
    df["Depression"] = (rng.random(n) < 1 / (1 + np.exp(-logit))).astype(int)
    return df


def clean_env(**extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(_SCRUB)}
    env.update(extra)
    return env


def run_script(script: str, *args: str, cwd: Path, env: dict[str, str] | None = None,
               check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        [sys.executable, str(SRC / script), *map(str, args)],
        cwd=cwd, env=env if env is not None else clean_env(),
        capture_output=True, text=True, timeout=300,
    )
    if check and proc.returncode != 0:
        pytest.fail(f"{script} exited {proc.returncode}\n--- stdout\n{proc.stdout}\n--- stderr\n{proc.stderr}")
    return proc


@pytest.fixture
def workdir(tmp_path: Path) -> Path:
    """A pipeline working directory with the repo's params.yaml."""
    shutil.copy(REPO / "params.yaml", tmp_path / "params.yaml")
    return tmp_path


@pytest.fixture
def raw_data(workdir: Path) -> Path:
    path = workdir / "data/raw/student_depression_dataset.csv"
    path.parent.mkdir(parents=True)
    make_raw().to_csv(path, index=False)
    return path


@pytest.fixture
def model_ready(workdir: Path, raw_data: Path) -> Path:
    run_script("preprocess.py", cwd=workdir)
    run_script("feature_extract.py", cwd=workdir)
    return workdir / "data/model_ready/student_depression_dataset_model_ready.csv"


@pytest.fixture
def mlflow_env(tmp_path: Path) -> dict[str, str]:
    """Environment pointing MLflow at a throwaway SQLite store (tracking + registry)."""
    return clean_env(MLFLOW_TRACKING_URI=f"sqlite:///{tmp_path / 'mlflow.db'}")
