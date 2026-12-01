#!/bin/bash
# Train the model as a containerised Slurm job. The image is given at submit time,
# from a registry or straight from the local Docker daemon:
#
#   mkdir -p ~/mlops-data
#   export KAGGLE_API_TOKEN=...                 # optional: MLFLOW_TRACKING_URI=...
#   sbatch --container-image=dockerd://mlops-train:latest \
#          --container-mounts="$HOME/mlops-data:/data" --container-workdir=/data \
#          infra/slurm/examples/train.sbatch
#
# dockerd:// needs the submitting user in the `docker` group on the compute node.
# Otherwise push the image to a registry (--container-image=ghcr.io/org/mlops-train:tag),
# or convert it once into a file on shared storage and point at that:
#   enroot import -o ~/mlops-train.sqsh dockerd://mlops-train:latest
#   sbatch --container-image="$HOME/mlops-train.sqsh" ...
#
# Pushing to a registry without auth (e.g. a self-hosted registry:2)? enroot probes it
# without an Accept header, which fails for Docker's default OCI index + attestation.
# Push a single Docker v2 manifest instead:
#   docker buildx build --provenance=false --sbom=false \
#     --output type=registry,name=REGISTRY/mlops-train:TAG,oci-mediatypes=false \
#     -f infra/slurm/examples/Dockerfile .
# and submit with --container-image=REGISTRY#mlops-train:TAG (note the '#').
#SBATCH --job-name=mlops-train
#SBATCH --cpus-per-task=4
#SBATCH --mem=4G
#SBATCH --time=00:30:00
#SBATCH --output=%x-%j.out
set -euo pipefail

exec /app/train-job.sh
