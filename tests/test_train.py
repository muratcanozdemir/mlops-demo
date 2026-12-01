"""train.py: local artifacts, and MLflow logging/registration when a tracking URI is set."""
import json

import joblib
import pandas as pd
import pytest
from catboost import CatBoostClassifier
from sklearn.ensemble import VotingClassifier
from sklearn.pipeline import Pipeline

from conftest import run_script

ARTIFACTS = {"metrics.json", "predictions.csv", "model.pkl", "mlflow_run.json"}
SCORES = {"accuracy", "precision", "recall", "f1", "roc_auc"}


def _train(workdir, model_ready, env=None):
    out = workdir / "out"
    out.mkdir()
    run_script("train.py", model_ready, workdir / "params.yaml", out, cwd=workdir, env=env)
    return out


def test_train_writes_artifacts_without_mlflow(workdir, model_ready):
    out = _train(workdir, model_ready)

    assert {p.name for p in out.iterdir()} == ARTIFACTS
    metrics = json.loads((out / "metrics.json").read_text())
    assert set(metrics["scores"]) == SCORES
    assert all(0.0 <= v <= 1.0 for v in metrics["scores"].values())
    assert metrics["roc_auc_log"] == metrics["scores"]["roc_auc"]
    assert len(metrics["confusion_matrix"]) == 2

    run = json.loads((out / "mlflow_run.json").read_text())
    assert run == {"tracking_uri": None, "run_id": None,
                   "model_name": "student-depression", "model_version": None}


def test_train_saves_full_pipeline_that_scores_raw_features(workdir, model_ready):
    """The saved artifact is the soft vote of logistic regression (with its scaler
    inside, fit on the train split only) and CatBoost, so it scores unscaled rows."""
    out = _train(workdir, model_ready)
    model = joblib.load(out / "model.pkl")
    X = pd.read_csv(model_ready).drop(columns=["target"]).head(10)

    assert isinstance(model, VotingClassifier) and model.voting == "soft"
    logreg, catboost = model.named_estimators_["logreg"], model.named_estimators_["catboost"]
    assert isinstance(logreg, Pipeline) and isinstance(catboost, CatBoostClassifier)
    assert model.predict(X).shape == (10,)
    # soft vote = mean of the members' probabilities
    expected = (logreg.predict_proba(X) + catboost.predict_proba(X)) / 2
    assert model.predict_proba(X) == pytest.approx(expected)


def test_catboost_settings_come_from_params(workdir, model_ready):
    params = (workdir / "params.yaml").read_text().replace("depth: 6", "depth: 3")
    (workdir / "params.yaml").write_text(params)
    out = _train(workdir, model_ready)
    catboost = joblib.load(out / "model.pkl").named_estimators_["catboost"]

    assert catboost.get_params()["depth"] == 3
    assert catboost.get_params()["random_seed"] == 42


def test_train_split_follows_params(workdir, model_ready):
    params = (workdir / "params.yaml").read_text().replace("test_size: 0.2", "test_size: 0.5")
    (workdir / "params.yaml").write_text(params)
    out = _train(workdir, model_ready)

    n = len(pd.read_csv(model_ready))
    assert len(pd.read_csv(out / "predictions.csv")) == n // 2


@pytest.mark.slow
def test_train_logs_and_registers_in_mlflow(workdir, model_ready, mlflow_env):
    from mlflow import MlflowClient

    env = {**mlflow_env, "GITHUB_SHA": "abc123", "TEAM_NAME": "testers"}
    out = _train(workdir, model_ready, env=env)
    run = json.loads((out / "mlflow_run.json").read_text())

    assert run["run_id"] and run["model_version"] == "1"
    client = MlflowClient(tracking_uri=mlflow_env["MLFLOW_TRACKING_URI"],
                          registry_uri=mlflow_env["MLFLOW_TRACKING_URI"])
    logged = client.get_run(run["run_id"]).data
    assert SCORES <= set(logged.metrics)
    assert logged.params["C"] == "1.0"
    assert logged.params["catboost.depth"] == "6"
    assert logged.tags["git_sha"] == "abc123" and logged.tags["team"] == "testers"
    version = client.get_model_version("student-depression", "1")
    assert version.run_id == run["run_id"]

    # The registered model loads back (skops trusted types) and scores like the local artifact
    import mlflow
    mlflow.set_tracking_uri(mlflow_env["MLFLOW_TRACKING_URI"])
    mlflow.set_registry_uri(mlflow_env["MLFLOW_TRACKING_URI"])
    try:
        loaded = mlflow.sklearn.load_model("models:/student-depression/1")
    finally:
        mlflow.set_tracking_uri(None)
        mlflow.set_registry_uri(None)
    X = pd.read_csv(model_ready).drop(columns=["target"]).head(10)
    local = joblib.load(out / "model.pkl")
    assert loaded.predict_proba(X) == pytest.approx(local.predict_proba(X))
