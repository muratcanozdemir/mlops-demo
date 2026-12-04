"""The Slurm disk usage collector, run on a temporary directory tree."""
import importlib.util
from types import SimpleNamespace

from conftest import REPO

spec = importlib.util.spec_from_file_location(
    "disk_usage", REPO / "infra/slurm/roles/disk_usage/files/disk_usage.py")
disk_usage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(disk_usage)


def test_sums_home_and_extra_paths_and_reports_the_filesystem(tmp_path):
    home, extra = tmp_path / "home", tmp_path / "extra-1234"
    home.mkdir()
    extra.mkdir()
    (home / "a").write_bytes(b"x" * 200_000)
    (extra / "b").write_bytes(b"x" * 300_000)
    user = SimpleNamespace(pw_name="alice", pw_dir=str(home), pw_uid=1234, pw_gid=1)

    records = disk_usage.collect([user], [str(tmp_path / "extra-{uid}"), str(tmp_path / "absent")])

    [(_, usage)] = [r for r in records if r[0]["kind"] == "user"]
    assert usage["user"] == "alice" and usage["failed"] == 0
    assert 500_000 <= usage["bytes"] < 700_000
    [(_, fs)] = [r for r in records if r[0]["kind"] == "filesystem"]
    assert 0 < fs["used"] <= fs["size"] and 0 <= fs["used_percent"] <= 100
    assert 0 <= fs.get("inodes_used_percent", 0) <= 100


def _repquota(monkeypatch, returncode, stdout):
    monkeypatch.setattr(disk_usage.shutil, "which", lambda _: "/usr/sbin/repquota")
    monkeypatch.setattr(disk_usage.subprocess, "run",
                        lambda *a, **k: SimpleNamespace(returncode=returncode, stdout=stdout))


def test_quota_rows_are_converted_and_limited_to_known_users(monkeypatch):
    _repquota(monkeypatch, 0, "User,BlockStatus,FileStatus,BlockUsed,FileUsed\n"
                              "root,ok,ok,20,2\nalice,ok,ok,2048,12\n")

    assert disk_usage.quotas("/home", [SimpleNamespace(pw_name="alice")]) == [
        {"user": "alice", "mount": "/home", "bytes": 2048 * 1024, "inodes": 12}]


def test_filesystem_without_quotas_reports_none(monkeypatch):
    _repquota(monkeypatch, 1, "")

    assert disk_usage.quotas("/", [SimpleNamespace(pw_name="alice")]) == []
