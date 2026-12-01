#!/bin/bash
set -euo pipefail

DATASET="${KAGGLE_DATASET:-adilshamim8/student-depression-dataset}"

mkdir -p data/raw data/preprocessed data/model_ready

# Kaggle credentials (KAGGLE_USERNAME / KAGGLE_KEY) are optional for public datasets.
auth=()
if [[ -n "${KAGGLE_USERNAME:-}" && -n "${KAGGLE_KEY:-}" ]]; then
  auth=(-u "${KAGGLE_USERNAME}:${KAGGLE_KEY}")
fi

# -f: fail on HTTP errors instead of saving an error page as the "zip"
curl -fsSL "${auth[@]}" -o data/raw/student-depression-dataset.zip \
  "https://www.kaggle.com/api/v1/datasets/download/${DATASET}"
unzip -o data/raw/student-depression-dataset.zip -d data/raw
rm data/raw/student-depression-dataset.zip
