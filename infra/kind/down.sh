#!/usr/bin/env bash
# Tear down the kind cluster (all data in it is lost). With ARC installed, uninstall
# the scale set first so GitHub forgets the `mlops` runners cleanly.
set -euo pipefail
CLUSTER=mlops

if ! kind get clusters 2>/dev/null | grep -qx "$CLUSTER"; then
  echo "no kind cluster '$CLUSTER'"; exit 0
fi
if helm --kube-context "kind-$CLUSTER" -n arc-runners status mlops >/dev/null 2>&1; then
  helm --kube-context "kind-$CLUSTER" -n arc-runners uninstall mlops --wait
fi
kind delete cluster --name "$CLUSTER"
