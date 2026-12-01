"""Train the classifier, write local artifacts, and log/register the model in MLflow.

Usage: train.py <model_ready.csv> <params.yaml> <out_dir>

MLflow logging is enabled when MLFLOW_TRACKING_URI is set (always the case on the
self-hosted runners); without it the script just writes the local artifacts.
"""
import json
import os
import sys
from pathlib import Path

import joblib
import pandas as pd
import yaml
from catboost import CatBoostClassifier
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import VotingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, auc, classification_report,
                             confusion_matrix, f1_score, precision_score,
                             recall_score, roc_curve)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

NUM_FEATS = ['Age', 'Academic Pressure', 'Work Pressure', 'CGPA',
             'Study Satisfaction', 'Job Satisfaction', 'Sleep Duration',
             'Work/Study Hours']

input_path, params_path, out_dir = sys.argv[1], sys.argv[2], Path(sys.argv[3])
all_params = yaml.safe_load(Path(params_path).read_text())
params = all_params["train"]
model_name = all_params["promote"]["model_name"]

df = pd.read_csv(input_path)
X = df.drop(columns=["target"]).astype({c: "float64" for c in NUM_FEATS})
y = df["target"]
print("Feature matrix shape:", X.shape)

# Split first, then fit the scaler on train only (no test leakage).
X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=params["test_size"], random_state=params["random_state"], stratify=y)

# Soft vote of a linear and a tree model: they make different errors, so the mean of
# their probabilities ranks better than either alone. The scaler only feeds the
# logistic regression (trees don't need it) and is fit on the train split only.
logreg = Pipeline([
    ("scale", ColumnTransformer([("num", StandardScaler(), NUM_FEATS)], remainder="passthrough")),
    ("clf", LogisticRegression(C=params["C"], max_iter=params["max_iter"])),
])
catboost = CatBoostClassifier(**params["catboost"], random_seed=params["random_state"],
                              verbose=0, allow_writing_files=False)
model = VotingClassifier([("logreg", logreg), ("catboost", catboost)], voting="soft")
model.fit(X_train, y_train)

y_pred = model.predict(X_test)
y_prob = model.predict_proba(X_test)[:, 1]
print("Soft-vote (logistic regression + CatBoost) classification report:")
print(classification_report(y_test, y_pred))

fpr, tpr, thresholds = roc_curve(y_test, y_prob)
scores = {
    "accuracy": accuracy_score(y_test, y_pred),
    "precision": precision_score(y_test, y_pred),
    "recall": recall_score(y_test, y_pred),
    "f1": f1_score(y_test, y_pred),
    "roc_auc": auc(fpr, tpr),
}

report = classification_report(y_test, y_pred, output_dict=True)
report.update({
    "confusion_matrix": confusion_matrix(y_test, y_pred).tolist(),
    "fpr": fpr.tolist(),
    "tpr": tpr.tolist(),
    "thresholds": thresholds.tolist(),
    "roc_auc_log": float(scores["roc_auc"]),
    "scores": {k: float(v) for k, v in scores.items()},
})
(out_dir / "metrics.json").write_text(json.dumps(report, indent=4))
pd.DataFrame({"y_true": y_test, "y_pred": y_pred, "y_prob": y_prob}).to_csv(
    out_dir / "predictions.csv", index=False)
joblib.dump(model, out_dir / "model.pkl")

run_info = {"tracking_uri": None, "run_id": None, "model_name": model_name, "model_version": None}
if os.environ.get("MLFLOW_TRACKING_URI"):
    import mlflow
    from mlflow.models import infer_signature

    mlflow.set_experiment(os.environ.get("MLFLOW_EXPERIMENT_NAME", "student-depression"))
    tags = {k: v for k, v in {
        "git_sha": os.environ.get("GITHUB_SHA"),
        "github_run_id": os.environ.get("GITHUB_RUN_ID"),
        "github_run_url": (f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}"
                           f"/actions/runs/{os.environ['GITHUB_RUN_ID']}"
                           if os.environ.get("GITHUB_RUN_ID") else None),
        "team": os.environ.get("TEAM_NAME"),
        "dataset_version": os.environ.get("DATASET_VERSION"),
    }.items() if v}

    with mlflow.start_run(tags=tags) as run:
        # flat keys (catboost.depth, ...): nested dicts would be logged as one string
        mlflow.log_params({**{k: v for k, v in params.items() if k != "catboost"},
                           **{f"catboost.{k}": v for k, v in params["catboost"].items()}})
        mlflow.log_metrics(scores)
        mlflow.log_dict(report, "metrics.json")
        info = mlflow.sklearn.log_model(
            model,
            name="model",
            registered_model_name=model_name,
            # MLflow saves sklearn models with skops, which only loads types it knows:
            # name the two this model adds (the CatBoost member, VotingClassifier's Bunch).
            skops_trusted_types=["catboost.core.CatBoostClassifier", "sklearn.utils._bunch.Bunch"],
            signature=infer_signature(X_test, y_pred),
            input_example=X_test.head(5),
        )
        run_info.update(
            tracking_uri=mlflow.get_tracking_uri(),
            run_id=run.info.run_id,
            model_version=str(info.registered_model_version),
        )
    print(f"MLflow run {run_info['run_id']} -> {model_name} v{run_info['model_version']}")

(out_dir / "mlflow_run.json").write_text(json.dumps(run_info, indent=2))
print("Files in out dir:", sorted(p.name for p in out_dir.iterdir()))
