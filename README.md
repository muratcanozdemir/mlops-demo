# mlops-demo

A local, closed MLOps loop: GitHub Actions on self-hosted runners runs a DVC + Nextflow
pipeline, MLflow tracks and registers every model, a champion/challenger gate decides
promotion, and Grafana shows model quality and pipeline logs.

```
push / weekly cron / manual
        │
        ▼
 self-hosted runner (Docker, ephemeral) ──► dvc pull ◄── MinIO (DVC remote)
        │
        ▼
 dvc repro: download → preprocess → feature-extract → train (Nextflow) → report
        │                                               │
        │                                               └─► MLflow: params, metrics, model vN
        ▼
 dvc push ─► MinIO      promote.py: vN beats @champion? ─► move alias
        │
        ▼
 commit dvc.lock + Report.MD, tag data-v*      run summary + logs ─► Loki ─► Grafana
```

| Service | URL (localhost only) | Purpose |
|---|---|---|
| MLflow | http://localhost:5000 | Experiments, model registry (`student-depression@champion`) |
| Grafana | http://localhost:3000 | Dashboard **MLOps → MLOps loop** (admin / `GRAFANA_ADMIN_PASSWORD`) |
| MinIO console | http://localhost:9001 | DVC remote `mlops-dvc-storage`, MLflow artifacts `mlflow-artifacts` |
| Loki | http://localhost:3100 | Pipeline + container logs (shipped by Alloy) |

## Bring up the stack

```bash
cd infra
cp .env.example .env      # set GITHUB_ACCESS_TOKEN and change every password
docker compose up -d --build
docker compose up -d --scale runner=2   # optional: parallel runners
```

`GITHUB_ACCESS_TOKEN`: a fine-grained PAT for this repo with **Administration: Read and write**.
The runners use it only to mint registration tokens. Each runner is ephemeral: it takes one job,
exits, and Docker restarts it as a fresh runner (labels `self-hosted, Linux, X64, mlops`).

> **Public repo + self-hosted runners:** the workflow has no `pull_request` trigger, so fork PRs
> cannot run code on your machine. Keep it that way, and under *Settings → Actions → General*
> require approval for workflows from outside collaborators.

## Data

`src/download.sh` pulls the Kaggle dataset `hopesb/student-depression-dataset` (Apache-2.0) with the
`kaggle` CLI; the original `adilshamim8/student-depression-dataset` was removed from Kaggle.
Set `KAGGLE_API_TOKEN` in `infra/.env` (kaggle.com → Settings → API). Override the source with `KAGGLE_DATASET`.

## Run locally without CI

With the stack up, the runner image has everything (Python deps, DVC, Nextflow, Java):

```bash
cd infra
docker compose run --rm --no-deps -v "$PWD/..:/repo" -w /repo --entrypoint bash runner \
  -c 'dvc pull --allow-missing; dvc repro && dvc push && python src/promote.py'
```

## Tuning

- Hyperparameters: `params.yaml` → `train` (DVC reruns training when they change).
- Promotion gate: `params.yaml` → `promote.min_improvement` on `promote.metric`.
- Versions: `requirements.txt` and `infra/mlflow/Dockerfile` must pin the same MLflow version.
