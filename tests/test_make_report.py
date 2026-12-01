"""make_report.py: Report.MD rendering."""
import json

import pytest

from conftest import clean_env, run_script

METRICS = {
    "confusion_matrix": [[50, 10], [5, 35]],
    "roc_auc_log": 0.91,
    "scores": {"accuracy": 0.85, "precision": 0.7778, "recall": 0.875, "f1": 0.8235, "roc_auc": 0.91},
}


@pytest.fixture
def outputs(workdir):
    out = workdir / "outputs"
    out.mkdir()
    (out / "metrics.json").write_text(json.dumps(METRICS))
    return out


def _report(workdir, run, **env):
    (workdir / "outputs/mlflow_run.json").write_text(json.dumps(run))
    run_script("make_report.py", cwd=workdir, env=clean_env(**env))
    return (workdir / "Report.MD").read_text()


def test_report_has_scores_and_confusion_matrix(workdir, outputs):
    report = _report(workdir, {"run_id": None})

    assert "| roc_auc | 0.9100 |" in report
    assert "| f1 | 0.8235 |" in report
    assert "| **actual 0** | 50 | 10 |" in report
    assert "| **actual 1** | 5 | 35 |" in report
    assert "## MLflow" not in report


def test_report_links_the_registered_model(workdir, outputs):
    run = {"tracking_uri": "http://mlflow:5000", "run_id": "r123",
           "model_name": "student-depression", "model_version": "4"}

    report = _report(workdir, run, MLFLOW_UI_URL="http://localhost:5000/")

    assert "Run: `r123`" in report
    assert "version **4**" in report
    # UI URL wins over the in-network tracking URI, trailing slash normalised
    assert "http://localhost:5000/#/models/student-depression/versions/4" in report


def test_report_falls_back_to_tracking_uri(workdir, outputs):
    run = {"tracking_uri": "http://mlflow:5000", "run_id": "r1",
           "model_name": "student-depression", "model_version": "1"}

    assert "http://mlflow:5000/#/models/" in _report(workdir, run)


def test_report_accepts_legacy_metrics_without_scores(workdir, outputs):
    legacy = {k: v for k, v in METRICS.items() if k != "scores"}
    (outputs / "metrics.json").write_text(json.dumps(legacy))

    assert "| roc_auc | 0.9100 |" in _report(workdir, {"run_id": None})
