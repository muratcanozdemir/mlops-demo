"""Render Report.MD from the training outputs (committed back to the repo by CI)."""
import json
import os
from pathlib import Path

metrics = json.loads(Path("outputs/metrics.json").read_text())
run = json.loads(Path("outputs/mlflow_run.json").read_text())
scores = metrics.get("scores", {"roc_auc": metrics.get("roc_auc_log")})
(tn, fp), (fn, tp) = metrics["confusion_matrix"]

lines = [
    "# Model report: student depression classifier",
    "",
    "| metric | value |",
    "|---|---|",
    *[f"| {k} | {v:.4f} |" for k, v in scores.items() if v is not None],
    "",
    "## Confusion matrix (test split)",
    "",
    "| | predicted 0 | predicted 1 |",
    "|---|---|---|",
    f"| **actual 0** | {tn} | {fp} |",
    f"| **actual 1** | {fn} | {tp} |",
    "",
]
if run.get("run_id"):
    ui = (os.environ.get("MLFLOW_UI_URL") or run["tracking_uri"] or "").rstrip("/")
    lines += [
        "## MLflow",
        "",
        f"- Run: `{run['run_id']}`",
        f"- Registered model: `{run['model_name']}` version **{run['model_version']}**",
        f"- UI (local): {ui}/#/models/{run['model_name']}/versions/{run['model_version']}",
        "",
        "Promotion to `@champion` is decided after this report by `src/promote.py`.",
        "",
    ]

Path("Report.MD").write_text("\n".join(lines))
print("✅ Report.MD written")
