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

## Kubernetes (kind) instead of Compose

The same stack on a local [kind](https://kind.sigs.k8s.io) cluster, with GitHub's
Actions Runner Controller (ARC) providing an autoscaling runner scale set `mlops`
(0-2 ephemeral runner pods, one per job). It reads the same `infra/.env`.

```bash
infra/kind/up.sh               # cluster + images + everything (idempotent, re-run to apply changes)
infra/kind/up.sh --no-runners  # without ARC: nothing gets registered with GitHub
infra/kind/down.sh             # uninstall the scale set, delete the cluster
```

| Service | URL (localhost only) |
|---|---|
| MLflow | http://localhost:15000 |
| Grafana | http://localhost:13000 |
| MinIO console | http://localhost:19001 |
| Loki | http://localhost:13100 |

Layout: `infra/kind/manifests/` (kustomize: MinIO, Postgres, MLflow), `infra/kind/values/`
(Helm: Loki, Alloy, Grafana, ARC scale set), `infra/kind/runner/` (ARC runner image).
Grafana's datasources/dashboard and the Postgres init script are shared with Compose.
Host ports differ from Compose, so both can run at once; `runs-on: mlops` matches either.
Requires `kind`, `kubectl`, `helm`, `docker`.

## Bare-metal Slurm (run Dockerized jobs)

A third, separate setup: Slurm installed directly on machines with Ansible, plus
[Pyxis](https://github.com/NVIDIA/pyxis) + [enroot](https://github.com/NVIDIA/enroot) so anyone
with a login can run a Docker image as a batch job. Ubuntu 24.04 packages (Slurm 23.11).

```bash
cd infra/slurm
# inventory/hosts.yml: this machine as controller + compute; add hosts under slurm_compute
uvx --python 3.13 --from ansible-core==2.22.1 ansible-playbook site.yml -K   # -K: sudo password
```

Submit a containerised job (the whole batch script runs inside the image):

```bash
sbatch infra/slurm/examples/hello.sbatch                      # ubuntu:24.04 smoke test

docker build -t mlops-train:latest -f infra/slurm/examples/Dockerfile .   # pipeline image
export KAGGLE_API_TOKEN=...                                   # optional: MLFLOW_TRACKING_URI
sbatch --container-image=dockerd://mlops-train:latest \
       --container-mounts="$HOME/mlops-data:/data" --container-workdir=/data \
       infra/slurm/examples/train.sbatch
```

Images can come from a registry (`--container-image=ghcr.io/org/img:tag`), the local Docker
daemon (`dockerd://`, needs the `docker` group) or a squashfs file (`enroot import`); see
`examples/train.sbatch`. Compute nodes are sized from `slurmd -C`, minus what the host keeps for
itself: `slurm_cpus_reserved` (default 2; extra whole cores are set aside with Slurm's
`CoreSpecCount`) and `slurm_memory_reserved_mb` (default 2048). `group_vars/all.yml` holds these and
the other knobs (partition, pinned enroot/Pyxis versions and checksums).

On Ubuntu >= 23.10 the playbook installs an AppArmor profile that allows user namespaces for
`/usr/bin/enroot-nsenter` only, rather than lifting the restriction system-wide.

Testing without touching this machine's packages: `infra/slurm/test/run.sh` builds two systemd
containers, runs the playbook over SSH (twice: the second run must change nothing), then runs
multi-node `srun`, containerised `srun`/`sbatch` and, with `KAGGLE_API_TOKEN` set, the training
image pushed through a registry. Test nodes are capped at 2 CPUs each (`TEST_NODE_CPUS`), the script
runs at the lowest CPU/IO priority, and apt uses the German mirror (`UBUNTU_MIRROR` to change).
The containers share the host kernel, so the AppArmor profile is loaded there during the test;
`test/cleanup.sh` (run automatically) unloads it, unless this host uses it for its own install.

## Data

`src/download.py` pulls the Kaggle dataset `hopesb/student-depression-dataset` (Apache-2.0) with
`kagglehub`; the original `adilshamim8/student-depression-dataset` was removed from Kaggle.
Set `KAGGLE_API_TOKEN` in `infra/.env` (kaggle.com → Settings → API). Override the source with `KAGGLE_DATASET`.

## Run locally without CI

With the stack up, the runner image has everything (Python deps, DVC, Nextflow, Java):

```bash
cd infra
docker compose run --rm --no-deps -v "$PWD/..:/repo" -w /repo --entrypoint bash runner \
  -c 'dvc pull --allow-missing; dvc repro && dvc push && python src/promote.py'
```

## Development

```bash
uv sync            # Python 3.12 venv from pyproject.toml + uv.lock (incl. pytest)
uv run pytest      # unit + integration tests of the pipeline scripts (~1 min)
uv run pytest -m "not slow"   # skip the MLflow-registry tests
```

The tests run every script exactly as DVC/Nextflow do (subprocess in a temp workdir) on synthetic
data with the real schema; MLflow tests use a throwaway SQLite registry, Loki a stub server,
and the Kaggle fetch is stubbed. CI: `.github/workflows/tests.yaml` on GitHub-hosted runners.

## Tuning

- Model: soft vote of logistic regression and CatBoost on the one-hot features (ROC AUC 0.9194 vs
  0.9179 for logistic regression alone on the held-out split; ahead in every fold of a 5-fold CV).
- Hyperparameters: `params.yaml` → `train`, CatBoost under `train.catboost` (DVC reruns training
  when they change).
- Promotion gate: a challenger takes `@champion` only if it beats it on `promote.metric` by **more than**
  `promote.min_improvement` (default 0.001; must be > 0 so ties and run-to-run jitter never promote).
- Dependencies: `pyproject.toml` + `uv.lock` (`uv add <pkg>`, `uv lock --upgrade-package <pkg>`).
  `pyproject.toml` and `infra/mlflow/Dockerfile` must pin the same MLflow version.
