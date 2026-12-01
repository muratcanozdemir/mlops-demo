"""preprocess.py and feature_extract.py: the data stages before training."""
import pandas as pd

from conftest import make_raw, run_script

PREPROCESSED = "data/preprocessed/student_depression_dataset_processed.csv"
MODEL_READY = "data/model_ready/student_depression_dataset_model_ready.csv"


def _write_raw(workdir, df):
    path = workdir / "data/raw/student_depression_dataset.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)


def test_preprocess_parses_sleep_hours_and_fills_unknowns_with_median(workdir):
    raw = make_raw(n=5)
    raw["Sleep Duration"] = ["'5-6 hours'", "'7-8 hours'", "Others", "'Less than 5 hours'", "'More than 8 hours'"]
    _write_raw(workdir, raw)

    run_script("preprocess.py", cwd=workdir)
    out = pd.read_csv(workdir / PREPROCESSED)

    # First number in the string; "Others" has none and gets the median of [5, 7, 5, 8] = 6.0
    assert out["Sleep Duration"].tolist() == [5.0, 7.0, 6.0, 5.0, 8.0]
    assert out["Sleep Duration"].notna().all()


def test_preprocess_adds_total_pressure_and_keeps_rows(workdir, raw_data):
    run_script("preprocess.py", cwd=workdir)
    raw = pd.read_csv(raw_data)
    out = pd.read_csv(workdir / PREPROCESSED)

    assert len(out) == len(raw)
    pd.testing.assert_series_equal(
        out["Total Pressure"], raw["Academic Pressure"] + raw["Work Pressure"], check_names=False)
    assert set(out["Depression"].unique()) <= {0, 1}


def test_feature_extract_produces_numeric_matrix_with_target(workdir, raw_data):
    run_script("preprocess.py", cwd=workdir)
    run_script("feature_extract.py", cwd=workdir)
    df = pd.read_csv(workdir / MODEL_READY)

    assert df.columns[-1] == "target"
    for dropped in ("id", "Depression", "Total Pressure", "Gender", "City"):
        assert dropped not in df.columns
    # One-hot columns with drop_first, e.g. Gender_Male but not Gender_Female
    assert "Gender_Male" in df.columns and "Gender_Female" not in df.columns
    assert any(c.startswith("Financial Stress_") for c in df.columns)
    assert df.notna().all().all()
    assert all(pd.api.types.is_numeric_dtype(t) or pd.api.types.is_bool_dtype(t) for t in df.dtypes)


def test_preprocess_fails_loudly_without_input(workdir):
    proc = run_script("preprocess.py", cwd=workdir, check=False)
    assert proc.returncode != 0
    assert "student_depression_dataset.csv" in proc.stderr
