"""Champion/challenger gate: move the `champion` alias to the freshly trained model
version if it beats the current champion on the configured metric.

Also attaches the Nextflow execution reports (nflogs/) to the training run and
writes promotion.json for the pipeline summary.
"""
import json
from pathlib import Path

import yaml
from mlflow import MlflowClient
from mlflow.exceptions import MlflowException

cfg = yaml.safe_load(Path("params.yaml").read_text())["promote"]
run = json.loads(Path("outputs/mlflow_run.json").read_text())
name, metric, min_improvement = cfg["model_name"], cfg["metric"], float(cfg["min_improvement"])

if not min_improvement > 0:
    raise SystemExit(f"promote.min_improvement must be > 0 (got {min_improvement}): "
                     "a tie or run-to-run jitter must not replace the champion")

if not run.get("run_id"):
    raise SystemExit("outputs/mlflow_run.json has no MLflow run; was MLFLOW_TRACKING_URI set during training?")

client = MlflowClient()
# Stores disagree on the type (REST: "1", SQL: 1); compare as strings
version = str(run["model_version"])
challenger = client.get_run(run["run_id"]).data.metrics[metric]

try:
    champ = client.get_model_version_by_alias(name, "champion")
    champ_score = client.get_run(champ.run_id).data.metrics.get(metric)
except MlflowException:
    champ, champ_score = None, None

champ_version = str(champ.version) if champ else None

if champ_version == version:
    decision = "already-champion"   # train stage was a DVC cache hit; nothing new
elif champ_score is None or challenger - champ_score > min_improvement:
    client.set_registered_model_alias(name, "champion", version)
    decision = "promoted"
else:
    client.set_registered_model_alias(name, "challenger", version)
    decision = "rejected"

if decision != "already-champion":
    client.set_tag(run["run_id"], "promotion", decision)
    client.set_model_version_tag(name, version, "promotion", decision)
    if Path("nflogs").is_dir():
        client.log_artifacts(run["run_id"], "nflogs", artifact_path="nextflow")

result = {
    "model_name": name,
    "model_version": version,
    "metric": metric,
    "min_improvement": min_improvement,
    "challenger_score": challenger,
    "champion_version_before": champ_version,
    "champion_score_before": champ_score,
    "decision": decision,
}
Path("promotion.json").write_text(json.dumps(result, indent=2))
print(json.dumps(result, indent=2))
