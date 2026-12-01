#!/usr/bin/env bash
# Remove the test containers/network and unload the enroot-nsenter AppArmor profile
# that the test playbook run loaded into the (shared) host kernel.
set -euo pipefail
docker rm -f slurm-node1 slurm-node2 slurm-registry >/dev/null 2>&1 || true
docker network rm mlops-slurm-test >/dev/null 2>&1 || true
# The kernel's profile list is root-only, so check and unload from a throwaway
# privileged container (it shares the host kernel's AppArmor policy).
# If this host runs the playbook for real, the profile is its own: keep it loaded.
if [[ -e /etc/apparmor.d/enroot-nsenter ]]; then
  echo "host uses the enroot-nsenter AppArmor profile itself: leaving it loaded"
  echo "cleaned up"
  exit 0
fi
docker run --rm --privileged ubuntu:24.04 sh -c '
  mount -t securityfs securityfs /sys/kernel/security 2>/dev/null || true
  f=/sys/kernel/security/apparmor/profiles
  if [ -r "$f" ] && grep -q "^enroot-nsenter " "$f"; then
    echo -n enroot-nsenter > /sys/kernel/security/apparmor/.remove && echo "unloaded AppArmor profile enroot-nsenter"
  fi'
echo "cleaned up"
