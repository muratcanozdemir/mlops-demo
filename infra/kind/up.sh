#!/usr/bin/env bash
# Bring up the MLOps loop on a local kind cluster. Idempotent: re-run to apply changes.
#
#   infra/kind/up.sh               # everything, incl. the ARC runner scale set `mlops`
#   infra/kind/up.sh --no-runners  # skip ARC (no registration with GitHub)
#
# Reads secrets from infra/.env (same file as the Compose stack; ENV_FILE overrides).
set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
INFRA=$(dirname "$HERE")
REPO=$(dirname "$INFRA")
CLUSTER=mlops
ENV_FILE=${ENV_FILE:-$INFRA/.env}

ARC_CHART_VERSION=0.15.1
LOKI_CHART_VERSION=21.6.4
ALLOY_CHART_VERSION=1.16.0
GRAFANA_CHART_VERSION=14.7.0
ARC_CHARTS=oci://ghcr.io/actions/actions-runner-controller-charts

WITH_RUNNERS=true
case "${1:-}" in
  "") ;;
  --no-runners) WITH_RUNNERS=false ;;
  *) echo "usage: $0 [--no-runners]" >&2; exit 2 ;;
esac

log() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }

for tool in kind kubectl helm docker; do
  command -v "$tool" >/dev/null || { echo "missing required tool: $tool" >&2; exit 1; }
done
[[ -f $ENV_FILE ]] || { echo "$ENV_FILE not found: cp infra/.env.example infra/.env and fill it in" >&2; exit 1; }
set -a
# shellcheck source=/dev/null
. "$ENV_FILE"
set +a

required=(MINIO_ROOT_USER MINIO_ROOT_PASSWORD PIPELINE_S3_ACCESS_KEY PIPELINE_S3_SECRET_KEY
          POSTGRES_PASSWORD GRAFANA_DB_PASSWORD GRAFANA_ADMIN_PASSWORD)
$WITH_RUNNERS && required+=(GITHUB_REPO_URL GITHUB_ACCESS_TOKEN KAGGLE_API_TOKEN)
for var in "${required[@]}"; do
  [[ -n ${!var:-} ]] || { echo "$var is empty in $ENV_FILE" >&2; exit 1; }
done

K=(kubectl --context "kind-$CLUSTER")
H=(helm --kube-context "kind-$CLUSTER")

# Secrets go through a 0600 temp file, never through command-line arguments.
TMP=$(mktemp -d); chmod 700 "$TMP"; trap 'rm -rf "$TMP"' EXIT
apply_secret() { # namespace name KEY=VALUE...
  local ns=$1 name=$2; shift 2
  ( umask 077; printf '%s\n' "$@" > "$TMP/$name.env" )
  "${K[@]}" -n "$ns" create secret generic "$name" --from-env-file="$TMP/$name.env" \
    --dry-run=client -o yaml | "${K[@]}" apply -f - >/dev/null
  echo "secret $ns/$name"
}
apply_configmap() { # namespace name --from-file=...
  local ns=$1 name=$2; shift 2
  "${K[@]}" -n "$ns" create configmap "$name" "$@" --dry-run=client -o yaml | "${K[@]}" apply -f - >/dev/null
  echo "configmap $ns/$name"
}

log "kind cluster '$CLUSTER'"
if kind get clusters 2>/dev/null | grep -qx "$CLUSTER"; then
  echo "exists"
else
  kind create cluster --config "$HERE/kind-config.yaml"
fi

log "Images"
docker build -q -t mlops-mlflow:local "$INFRA/mlflow"
images=(mlops-mlflow:local)
if $WITH_RUNNERS; then
  docker build -q -t mlops-arc-runner:local -f "$HERE/runner/Dockerfile" "$REPO"
  images+=(mlops-arc-runner:local)
fi
kind load docker-image --name "$CLUSTER" "${images[@]}"

log "Namespaces, secrets, config"
for ns in mlops arc-systems arc-runners; do
  "${K[@]}" create namespace "$ns" --dry-run=client -o yaml | "${K[@]}" apply -f - >/dev/null
done
apply_secret mlops mlops-secrets \
  "MINIO_ROOT_USER=$MINIO_ROOT_USER" "MINIO_ROOT_PASSWORD=$MINIO_ROOT_PASSWORD" \
  "PIPELINE_S3_ACCESS_KEY=$PIPELINE_S3_ACCESS_KEY" "PIPELINE_S3_SECRET_KEY=$PIPELINE_S3_SECRET_KEY" \
  "POSTGRES_PASSWORD=$POSTGRES_PASSWORD" "GRAFANA_DB_PASSWORD=$GRAFANA_DB_PASSWORD"
apply_secret mlops grafana-admin "admin-user=admin" "admin-password=$GRAFANA_ADMIN_PASSWORD"
# Shared with the Compose stack: one source of truth for these files
apply_configmap mlops postgres-init --from-file="$INFRA/postgres/init-grafana-reader.sh"
apply_configmap mlops grafana-datasources --from-file="$INFRA/grafana/provisioning/datasources/datasources.yaml"
apply_configmap mlops grafana-dashboard-providers --from-file="$INFRA/grafana/provisioning/dashboards/dashboards.yaml"
apply_configmap mlops grafana-dashboards --from-file="$INFRA/grafana/dashboards/mlops/"
apply_configmap mlops grafana-dashboards-cluster --from-file="$INFRA/grafana/dashboards/cluster/"

log "MinIO, Postgres, MLflow (kustomize)"
"${K[@]}" apply -k "$HERE/manifests"

log "Loki, Alloy, Grafana (Helm)"
helm repo add grafana https://grafana.github.io/helm-charts --force-update >/dev/null
helm repo add grafana-community https://grafana-community.github.io/helm-charts --force-update >/dev/null
helm repo update grafana grafana-community >/dev/null
"${H[@]}" upgrade --install loki grafana-community/loki --version "$LOKI_CHART_VERSION" \
  -n mlops -f "$HERE/values/loki.yaml" --wait --timeout 10m
"${H[@]}" upgrade --install alloy grafana/alloy --version "$ALLOY_CHART_VERSION" \
  -n mlops -f "$HERE/values/alloy.yaml" --wait
"${H[@]}" upgrade --install grafana grafana-community/grafana --version "$GRAFANA_CHART_VERSION" \
  -n mlops -f "$HERE/values/grafana.yaml" --wait
# Pick up changed ConfigMaps / secrets on re-runs right away
"${K[@]}" -n mlops rollout restart deployment/grafana deployment/alloy >/dev/null

log "Waiting for MinIO setup and MLflow"
"${K[@]}" -n mlops wait --for=condition=complete job/minio-setup --timeout=5m
"${K[@]}" -n mlops rollout status statefulset/postgres --timeout=5m
"${K[@]}" -n mlops rollout status deployment/mlflow --timeout=10m

if $WITH_RUNNERS; then
  log "Actions Runner Controller + scale set 'mlops'"
  apply_secret arc-runners runner-env \
    "AWS_ACCESS_KEY_ID=$PIPELINE_S3_ACCESS_KEY" "AWS_SECRET_ACCESS_KEY=$PIPELINE_S3_SECRET_KEY" \
    "KAGGLE_API_TOKEN=$KAGGLE_API_TOKEN"
  apply_secret arc-runners arc-github "github_token=$GITHUB_ACCESS_TOKEN"
  "${K[@]}" apply -f "$HERE/runner/aliases.yaml"
  "${H[@]}" upgrade --install arc "$ARC_CHARTS/gha-runner-scale-set-controller" \
    --version "$ARC_CHART_VERSION" -n arc-systems --wait
  "${H[@]}" upgrade --install mlops "$ARC_CHARTS/gha-runner-scale-set" \
    --version "$ARC_CHART_VERSION" -n arc-runners -f "$HERE/values/arc-runner-set.yaml" \
    --set-string githubConfigUrl="$GITHUB_REPO_URL" --wait
fi

log "Ready"
cat <<EOF
  MLflow         http://localhost:15000
  Grafana        http://localhost:13000   (admin / GRAFANA_ADMIN_PASSWORD) -> MLOps -> MLOps loop
  MinIO console  http://localhost:19001
  Loki           http://localhost:13100
  kubectl        kubectl --context kind-$CLUSTER get pods -A
EOF
$WITH_RUNNERS && echo "  Runners        scale set 'mlops' (0-2 ephemeral pods, created per job)"
exit 0
