#!/usr/bin/env bash
# Test the playbook against two throwaway systemd containers, then run real jobs:
# multi-node srun, a containerised srun and sbatch (Pyxis + enroot), and an
# idempotency re-run. With KAGGLE_API_TOKEN set, also the real flow: build the
# training image, push it to a registry, `sbatch` examples/train.sbatch.
# KEEP=1 leaves the containers running afterwards; UBUNTU_MIRROR overrides the
# test nodes' apt mirror (default: de.archive.ubuntu.com).
#
# Note: the containers share the host kernel. On Ubuntu >= 23.10 the playbook loads
# the enroot-nsenter AppArmor profile, which therefore lands in the host's kernel
# (it only matches /usr/bin/enroot-nsenter). test/cleanup.sh removes it again.
set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
SLURM_DIR=$(dirname "$HERE")
WORK=$HERE/.work
IMAGE=mlops-slurm-test-node
NET=mlops-slurm-test
NODES=(slurm-node1 slurm-node2)
ANSIBLE_PLAYBOOK=${ANSIBLE_PLAYBOOK:-"uvx --python 3.13 --from ansible-core==2.22.1 ansible-playbook"}
# Lowest CPU and I/O priority for everything this script runs on the host
renice -n 19 -p $$ >/dev/null
ionice -c3 -p $$ 2>/dev/null || true

log() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
on_node() { docker exec "${NODES[0]}" su - alice -c "$1"; }

mkdir -p "$WORK"
[[ -f $WORK/id_ed25519 ]] || ssh-keygen -q -t ed25519 -N '' -f "$WORK/id_ed25519"

log "Test nodes"
docker build -q -t "$IMAGE" ${UBUNTU_MIRROR:+--build-arg UBUNTU_MIRROR="$UBUNTU_MIRROR"} \
  -f "$HERE/Dockerfile.node" "$HERE" >/dev/null
docker network inspect "$NET" >/dev/null 2>&1 || docker network create "$NET" >/dev/null
for i in "${!NODES[@]}"; do
  node=${NODES[$i]}
  docker rm -f "$node" >/dev/null 2>&1 || true
  # Capped, so a test run never starves the host's own workload
  docker run -d --name "$node" --hostname "$node" --network "$NET" --cpus "${TEST_NODE_CPUS:-2}" \
    --privileged --cgroupns=private --tmpfs /tmp:exec,mode=1777 --tmpfs /run --tmpfs /run/lock \
    -p "127.0.0.1:220$((i + 1)):22" "$IMAGE" >/dev/null
  docker cp "$WORK/id_ed25519.pub" "$node:/home/ansible/.ssh/authorized_keys"
  docker exec "$node" chown ansible:ansible /home/ansible/.ssh/authorized_keys
  # Real hosts have securityfs mounted (AppArmor's interface); containers don't
  docker exec "$node" sh -c 'mountpoint -q /sys/kernel/security || mount -t securityfs securityfs /sys/kernel/security'
done
for i in "${!NODES[@]}"; do
  until ssh -q -i "$WORK/id_ed25519" -p "220$((i + 1))" -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile=/dev/null -o ConnectTimeout=2 ansible@127.0.0.1 true; do sleep 1; done
done
echo "nodes up: ${NODES[*]}"

cd "$SLURM_DIR"
log "Playbook"
$ANSIBLE_PLAYBOOK -i test/inventory.yml site.yml

log "Idempotency (second run must change nothing)"
recap=$($ANSIBLE_PLAYBOOK -i test/inventory.yml site.yml | tee /dev/stderr | grep -E '^slurm-node[0-9]+ +:')
if grep -vqE 'changed=0 ' <<<"$recap"; then echo "FAIL: second run changed something" >&2; exit 1; fi

log "Cluster"
on_node "sinfo --Node --long"

if [[ -n ${EXPECT_JOB_CPUS:-} ]]; then
  log "CPUs available to jobs (expect $EXPECT_JOB_CPUS per node)"
  on_node "srun --nodes=1 --ntasks=1 --cpus-per-task=$EXPECT_JOB_CPUS nproc"
  if on_node "srun --immediate=5 --nodes=1 --cpus-per-task=$((EXPECT_JOB_CPUS + 1)) true" 2>/dev/null; then
    echo "FAIL: a job got more than $EXPECT_JOB_CPUS CPUs" >&2; exit 1
  fi
  echo "a job asking for $((EXPECT_JOB_CPUS + 1)) CPUs is refused"
fi

log "Disk usage collector (timer active; dry run, the test nodes have no Loki)"
for node in "${NODES[@]}"; do
  docker exec "$node" systemctl is-active disk-usage.timer
  docker exec "$node" python3 /usr/local/libexec/disk_usage.py --dry-run | grep -F '\"user\": \"alice\"'
  docker exec "$node" systemd-analyze verify /etc/systemd/system/disk-usage.service /etc/systemd/system/disk-usage.timer
done

log "Plain multi-node job"
on_node "srun --nodes=2 --ntasks=2 hostname | sort"

log "Container job (srun --container-image)"
on_node "srun --container-image=ubuntu:24.04 grep PRETTY_NAME /etc/os-release"

log "Container job as a second user on the same node"
on_node "srun -w ${NODES[0]} --container-image=ubuntu:24.04 true"
docker exec "${NODES[0]}" su - bob -c "srun -w ${NODES[0]} --container-image=ubuntu:24.04 true"

log "Container batch job (sbatch examples/hello.sbatch)"
docker cp "$SLURM_DIR/examples/hello.sbatch" "${NODES[0]}:/home/alice/hello.sbatch"
docker exec "${NODES[0]}" chown alice:alice /home/alice/hello.sbatch
job=$(on_node "sbatch --parsable hello.sbatch")
for _ in $(seq 120); do
  state=$(on_node "scontrol show job $job" | grep -oP 'JobState=\K\S+')
  [[ $state =~ ^(COMPLETED|FAILED|CANCELLED|TIMEOUT|OUT_OF_MEMORY|NODE_FAIL)$ ]] && break
  sleep 2
done
on_node "cat hello-container-$job.out"
[[ $state == COMPLETED ]] || { echo "FAIL: batch job $job ended $state" >&2; exit 1; }

if [[ -n ${KAGGLE_API_TOKEN:-} ]]; then
  log "Dockerized training job (image pushed to a registry, examples/train.sbatch)"
  REPO=$(cd "$SLURM_DIR/../.." && pwd)
  docker rm -f slurm-registry >/dev/null 2>&1 || true
  docker run -d --name slurm-registry --network "$NET" --cpus 1 -p 127.0.0.1:5005:5000 registry:2 >/dev/null
  until curl -fs -o /dev/null http://127.0.0.1:5005/v2/; do sleep 1; done
  # Single Docker v2 manifest, no attestation: see the note in examples/train.sbatch
  docker buildx build -q --provenance=false --sbom=false \
    --output type=registry,name=localhost:5005/mlops-train:latest,oci-mediatypes=false \
    -f "$SLURM_DIR/examples/Dockerfile" "$REPO" >/dev/null
  for node in "${NODES[@]}"; do  # test registry is plain HTTP
    docker exec "$node" sh -c 'echo "ENROOT_ALLOW_HTTP y" > /etc/enroot/enroot.conf.d/90-test-registry.conf'
  done
  docker cp "$SLURM_DIR/examples/train.sbatch" "${NODES[0]}:/home/alice/train.sbatch"
  docker exec "${NODES[0]}" sh -c 'chown alice:alice /home/alice/train.sbatch && su alice -c "mkdir -p ~/mlops-data"'
  # token travels via the environment, never on a command line
  job=$(docker exec -e KAGGLE_API_TOKEN "${NODES[0]}" su -w KAGGLE_API_TOKEN - alice -c \
    'export KAGGLE_API_TOKEN; sbatch --parsable --container-image=slurm-registry:5000#mlops-train:latest \
       --container-mounts="$HOME/mlops-data:/data" --container-workdir=/data train.sbatch')
  for _ in $(seq 150); do
    state=$(on_node "scontrol show job $job" | grep -oP 'JobState=\K\S+')
    [[ $state =~ ^(COMPLETED|FAILED|CANCELLED|TIMEOUT|OUT_OF_MEMORY|NODE_FAIL)$ ]] && break
    sleep 4
  done
  on_node "grep -E '^(pyxis|metrics|artifacts)' mlops-train-$job.out"
  [[ $state == COMPLETED ]] || { echo "FAIL: training job $job ended $state" >&2; exit 1; }
else
  echo "(KAGGLE_API_TOKEN not set: skipping the Dockerized training job)"
fi

log "PASSED"
if [[ ${KEEP:-0} != 1 ]]; then
  "$HERE/cleanup.sh"
else
  echo "KEEP=1: containers left running; remove with test/cleanup.sh"
fi
