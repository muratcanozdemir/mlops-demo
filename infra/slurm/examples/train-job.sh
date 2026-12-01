#!/bin/bash
# Runs inside the job container (see train.sbatch). The working directory is the
# mounted data directory; code and params come from the image (/app).
# Optional env (exported when submitting): KAGGLE_API_TOKEN, MLFLOW_TRACKING_URI.
set -euo pipefail
# Pyxis passes the job's environment into the container, so the submitting host's
# PATH replaces the image's: put the image's venv back in front.
export PATH=/opt/venv/bin:$PATH

out="outputs/slurm-${SLURM_JOB_ID:-local}"
mkdir -p "$out"

python /app/src/download.py
python /app/src/preprocess.py
python /app/src/feature_extract.py
python /app/src/train.py data/model_ready/student_depression_dataset_model_ready.csv /app/params.yaml "$out"

python - "$out" <<'EOF'
import json, sys
scores = json.load(open(f"{sys.argv[1]}/metrics.json"))["scores"]
print("metrics:", {k: round(v, 4) for k, v in scores.items()})
EOF
echo "artifacts in $(pwd)/$out"
