"""promote.py: the champion/challenger gate against a real (SQLite) MLflow registry."""
import json
import re

import pytest
import yaml

from conftest import REPO, run_script

pytestmark = pytest.mark.slow

MODEL = "student-depression"


@pytest.fixture
def registry(workdir, mlflow_env, monkeypatch):
    """Returns (client, register) where register(roc_auc) logs a run with that score,
    registers a model version for it, and writes outputs/mlflow_run.json like train.py does."""
    import mlflow
    from mlflow import MlflowClient
    from sklearn.dummy import DummyClassifier

    uri = mlflow_env["MLFLOW_TRACKING_URI"]
    monkeypatch.chdir(workdir)  # local artifact store lands in the tmp dir
    mlflow.set_tracking_uri(uri)
    mlflow.set_registry_uri(uri)
    mlflow.set_experiment("student-depression")
    (workdir / "outputs").mkdir()

    def register(roc_auc: float) -> str:
        with mlflow.start_run() as run:
            mlflow.log_metric("roc_auc", roc_auc)
            info = mlflow.sklearn.log_model(
                DummyClassifier().fit([[0], [1]], [0, 1]), name="model", registered_model_name=MODEL)
        version = str(info.registered_model_version)
        (workdir / "outputs/mlflow_run.json").write_text(json.dumps({
            "tracking_uri": uri, "run_id": run.info.run_id, "model_name": MODEL, "model_version": version}))
        return version

    yield MlflowClient(tracking_uri=uri, registry_uri=uri), register
    # both are process-global: leaving the registry set would leak into later tests
    mlflow.set_tracking_uri(None)
    mlflow.set_registry_uri(None)


def _promote(workdir, mlflow_env, check=True):
    proc = run_script("promote.py", cwd=workdir, env=mlflow_env, check=check)
    return proc, (json.loads((workdir / "promotion.json").read_text()) if proc.returncode == 0 else None)


def _champion(client):
    return str(client.get_model_version_by_alias(MODEL, "champion").version)


def test_first_model_becomes_champion(workdir, mlflow_env, registry):
    client, register = registry
    v1 = register(0.80)

    _, result = _promote(workdir, mlflow_env)

    assert result["decision"] == "promoted"
    assert result["champion_version_before"] is None
    assert _champion(client) == v1
    assert client.get_model_version(MODEL, v1).tags["promotion"] == "promoted"


def test_better_challenger_takes_the_alias(workdir, mlflow_env, registry):
    client, register = registry
    register(0.80)
    _promote(workdir, mlflow_env)
    v2 = register(0.85)

    _, result = _promote(workdir, mlflow_env)

    assert result["decision"] == "promoted"
    assert result["champion_score_before"] == pytest.approx(0.80)
    assert _champion(client) == v2


def test_worse_challenger_is_rejected(workdir, mlflow_env, registry):
    client, register = registry
    v1 = register(0.85)
    _promote(workdir, mlflow_env)
    v2 = register(0.80)

    _, result = _promote(workdir, mlflow_env)

    assert result["decision"] == "rejected"
    assert _champion(client) == v1
    assert str(client.get_model_version_by_alias(MODEL, "challenger").version) == v2
    assert client.get_run(client.get_model_version(MODEL, v2).run_id).data.tags["promotion"] == "rejected"


def _set_min_improvement(workdir, value):
    params = (workdir / "params.yaml").read_text()
    params = re.sub(r"min_improvement: \S+", f"min_improvement: {value}", params)
    (workdir / "params.yaml").write_text(params)


def test_repo_threshold_is_positive():
    assert yaml.safe_load((REPO / "params.yaml").read_text())["promote"]["min_improvement"] > 0


@pytest.mark.parametrize("score", [0.80, 0.8004, 0.7996], ids=["tie", "jitter-up", "jitter-down"])
def test_ties_and_jitter_do_not_replace_the_champion(workdir, mlflow_env, registry, score):
    client, register = registry
    _set_min_improvement(workdir, 0.001)
    v1 = register(0.80)
    _promote(workdir, mlflow_env)
    register(score)  # within the threshold (strictly greater is required)

    _, result = _promote(workdir, mlflow_env)

    assert result["decision"] == "rejected"
    assert _champion(client) == v1


def test_improvement_beyond_threshold_is_promoted(workdir, mlflow_env, registry):
    client, register = registry
    _set_min_improvement(workdir, 0.001)
    register(0.80)
    _promote(workdir, mlflow_env)
    v2 = register(0.8015)

    _, result = _promote(workdir, mlflow_env)

    assert result["decision"] == "promoted"
    assert _champion(client) == v2


def test_min_improvement_threshold_is_enforced(workdir, mlflow_env, registry):
    client, register = registry
    _set_min_improvement(workdir, 0.05)
    v1 = register(0.80)
    _promote(workdir, mlflow_env)
    register(0.82)  # better, but by less than 0.05

    _, result = _promote(workdir, mlflow_env)

    assert result["decision"] == "rejected"
    assert result["min_improvement"] == 0.05
    assert _champion(client) == v1


@pytest.mark.parametrize("value", ["0.0", "-0.01"])
def test_non_positive_threshold_is_refused(workdir, mlflow_env, registry, value):
    client, register = registry
    _set_min_improvement(workdir, value)
    register(0.80)

    proc, _ = _promote(workdir, mlflow_env, check=False)

    assert proc.returncode != 0
    assert "must be > 0" in proc.stderr


def test_rerun_on_cache_hit_is_a_noop(workdir, mlflow_env, registry):
    """dvc repro skipped training, so mlflow_run.json still names the current champion."""
    client, register = registry
    v1 = register(0.80)
    _promote(workdir, mlflow_env)

    _, result = _promote(workdir, mlflow_env)

    assert result["decision"] == "already-champion"
    assert _champion(client) == v1


def test_nextflow_reports_are_attached_to_the_run(workdir, mlflow_env, registry):
    client, register = registry
    register(0.80)
    (workdir / "nflogs").mkdir()
    (workdir / "nflogs/report.html").write_text("<html></html>")

    _promote(workdir, mlflow_env)

    run_id = json.loads((workdir / "outputs/mlflow_run.json").read_text())["run_id"]
    assert [a.path for a in client.list_artifacts(run_id, "nextflow")] == ["nextflow/report.html"]


def test_fails_when_training_did_not_log_to_mlflow(workdir, mlflow_env):
    (workdir / "outputs").mkdir()
    (workdir / "outputs/mlflow_run.json").write_text(json.dumps(
        {"tracking_uri": None, "run_id": None, "model_name": MODEL, "model_version": None}))

    proc, _ = _promote(workdir, mlflow_env, check=False)

    assert proc.returncode != 0
    assert "no MLflow run" in proc.stderr
