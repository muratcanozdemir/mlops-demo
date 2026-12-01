#!/bin/bash
# Smoke test: the whole batch script runs inside the container image (Pyxis).
#   sbatch infra/slurm/examples/hello.sbatch && squeue
#SBATCH --job-name=hello-container
#SBATCH --container-image=ubuntu:24.04
#SBATCH --cpus-per-task=1
#SBATCH --mem=512M
#SBATCH --time=00:05:00
#SBATCH --output=%x-%j.out
set -euo pipefail

grep PRETTY_NAME /etc/os-release
echo "running as $(id -un) on ${SLURMD_NODENAME} in job ${SLURM_JOB_ID} with ${SLURM_CPUS_PER_TASK} CPU"
