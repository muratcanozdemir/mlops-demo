"""Push log lines to Loki (stdlib only).

  loki_push.py --label event=summary --label status=success --file summary.json
  loki_push.py --label event=log --file pipeline.log --each-line

Labels job=mlops-pipeline and repo are always set. LOKI_URL defaults to http://loki:3100.
"""
import argparse
import json
import os
import sys
import time
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--label", action="append", default=[], help="key=value stream label")
ap.add_argument("--file", required=True)
ap.add_argument("--each-line", action="store_true", help="one Loki entry per line instead of one for the whole file")
args = ap.parse_args()

labels = {"job": "mlops-pipeline", "repo": os.environ.get("GITHUB_REPOSITORY", "local")}
labels.update(kv.split("=", 1) for kv in args.label)

try:
    text = open(args.file, encoding="utf-8", errors="replace").read()
except FileNotFoundError:
    print(f"loki_push: {args.file} not found, skipping")
    sys.exit(0)

entries = [l for l in text.splitlines() if l.strip()] if args.each_line else [text.strip()]
now = time.time_ns()
# Distinct, increasing timestamps keep line order in Loki
values = [[str(now + i), line] for i, line in enumerate(entries)]

url = os.environ.get("LOKI_URL", "http://loki:3100").rstrip("/") + "/loki/api/v1/push"
body = json.dumps({"streams": [{"stream": labels, "values": values}]}).encode()
req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
with urllib.request.urlopen(req, timeout=10) as resp:
    print(f"loki_push: {len(values)} entr{'y' if len(values) == 1 else 'ies'} -> {url} ({resp.status})")
