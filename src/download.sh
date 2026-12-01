#!/bin/bash
# Fetch the raw dataset from Kaggle. The kaggle CLI authenticates with
# KAGGLE_API_TOKEN (set on the runner via infra/.env) or ~/.kaggle/access_token.
set -euo pipefail

DATASET="${KAGGLE_DATASET:-hopesb/student-depression-dataset}"

rm -rf data/raw
mkdir -p data/raw
kaggle datasets download "$DATASET" --path data/raw --unzip --quiet

# Upstream ships "Student Depression Dataset.csv"; the pipeline expects a stable name.
mv "data/raw/Student Depression Dataset.csv" data/raw/student_depression_dataset.csv
ls -l data/raw
