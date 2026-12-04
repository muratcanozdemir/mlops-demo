#!/usr/bin/env python3
"""Measure disk usage per user and push it to Loki (stdlib only; run as root).

JSON lines, by kind:
  user        bytes inside $HOME plus the extra per-user paths (du)
  quota       bytes and inodes the user owns on a filesystem with user quotas (repquota)
  filesystem  space and inode fill level of each filesystem holding those directories
The two per-user figures can count the same files: never add them up. Settings come from the environment:
LOKI_URL, DISK_USAGE_EXTRA_PATHS (space separated, may use {uid} and {gid}).
"""
import argparse
import csv
import json
import os
import pwd
import shutil
import socket
import subprocess
import time
import urllib.request


def human_users():
    return [u for u in pwd.getpwall() if 1000 <= u.pw_uid < 60000 and os.path.isdir(u.pw_dir)]


def du_bytes(path):
    """Allocated bytes on this filesystem; None if du could not measure it."""
    out = subprocess.run(["du", "-sx", "--block-size=1", "--", path], capture_output=True, text=True)
    # Exit 1 with a total: files vanished or were unreadable mid-walk; the total stands
    return int(out.stdout.split()[0]) if out.stdout else None


def quotas(mount, users):
    """Per-user quota accounting on `mount`; empty if it has no user quotas."""
    if not shutil.which("repquota"):
        return []
    out = subprocess.run(["repquota", "-u", "-O", "csv", mount], capture_output=True, text=True)
    if out.returncode != 0:
        return []
    names = {u.pw_name for u in users}
    return [{"user": row["User"], "mount": mount, "bytes": int(row["BlockUsed"]) * 1024,
             "inodes": int(row["FileUsed"])}
            for row in csv.DictReader(out.stdout.splitlines()) if row["User"] in names]


def filesystem(mount):
    usage, vfs = shutil.disk_usage(mount), os.statvfs(mount)
    record = {"mount": mount, "used": usage.used, "size": usage.total,
              "used_percent": round(100 * usage.used / (usage.used + usage.free), 1)}
    if vfs.f_files:  # some filesystems (btrfs) have no fixed number of inodes
        record["inodes_used_percent"] = round(100 * (vfs.f_files - vfs.f_ffree) / vfs.f_files, 1)
    return record


def collect(users, extra_paths):
    records, mounts = [], set()
    for user in users:
        paths = [user.pw_dir] + [p.format(uid=user.pw_uid, gid=user.pw_gid) for p in extra_paths]
        sizes = {p: du_bytes(p) for p in paths if os.path.isdir(p)}
        records.append(({"kind": "user"},
                        {"user": user.pw_name, "bytes": sum(s for s in sizes.values() if s is not None),
                         "failed": sum(s is None for s in sizes.values())}))
        for path in sizes:
            mount = os.path.realpath(path)
            while not os.path.ismount(mount):
                mount = os.path.dirname(mount)
            mounts.add(mount)
    for mount in sorted(mounts):
        records.append(({"kind": "filesystem"}, filesystem(mount)))
        records += [({"kind": "quota"}, q) for q in quotas(mount, users)]
    return records


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="print instead of pushing")
    args = ap.parse_args()

    records = collect(human_users(), os.environ.get("DISK_USAGE_EXTRA_PATHS", "").split())
    base = {"job": "disk-usage", "host": socket.gethostname()}
    now = str(time.time_ns())
    streams = {}
    for labels, line in records:
        streams.setdefault(labels["kind"], {"stream": base | labels, "values": []})
        streams[labels["kind"]]["values"].append([now, json.dumps(line)])
    if args.dry_run or not streams:
        print(json.dumps({"streams": list(streams.values())}, indent=2))
        return
    url = os.environ.get("LOKI_URL", "http://127.0.0.1:3100").rstrip("/") + "/loki/api/v1/push"
    req = urllib.request.Request(url, data=json.dumps({"streams": list(streams.values())}).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        print(f"disk_usage: {len(records)} records -> {url} ({resp.status})")


if __name__ == "__main__":
    main()
