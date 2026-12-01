"""loki_push.py against a stub Loki push endpoint."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from conftest import clean_env, run_script


@pytest.fixture
def loki():
    """Stub server recording (path, json body) of every push."""
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            received.append((self.path, self.headers["Content-Type"], json.loads(body)))
            self.send_response(204)
            self.end_headers()

        def log_message(self, format, *args):  # silence request logging
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", received
    server.shutdown()


def _push(tmp_path, url, *args, **env):
    return run_script("loki_push.py", *args, cwd=tmp_path, env=clean_env(LOKI_URL=url, **env))


def test_pushes_whole_file_as_one_entry_with_labels(tmp_path, loki):
    url, received = loki
    (tmp_path / "summary.json").write_text('{"status": "success"}\n')

    _push(tmp_path, url, "--label", "event=summary", "--label", "status=success",
          "--file", "summary.json", GITHUB_REPOSITORY="me/repo")

    [(path, ctype, body)] = received
    assert path == "/loki/api/v1/push" and ctype == "application/json"
    [stream] = body["streams"]
    assert stream["stream"] == {"job": "mlops-pipeline", "repo": "me/repo",
                                "event": "summary", "status": "success"}
    assert [v[1] for v in stream["values"]] == ['{"status": "success"}']


def test_each_line_mode_skips_blanks_and_keeps_order(tmp_path, loki):
    url, received = loki
    (tmp_path / "pipeline.log").write_text("first\n\nsecond\n   \nthird\n")

    _push(tmp_path, url, "--label", "event=log", "--file", "pipeline.log", "--each-line")

    values = received[0][2]["streams"][0]["values"]
    assert [line for _, line in values] == ["first", "second", "third"]
    timestamps = [int(ts) for ts, _ in values]
    assert timestamps == sorted(set(timestamps)), "timestamps must be unique and increasing"
    assert received[0][2]["streams"][0]["stream"]["repo"] == "local"


def test_label_values_may_contain_equals(tmp_path, loki):
    url, received = loki
    (tmp_path / "f.txt").write_text("x")

    _push(tmp_path, url, "--label", "note=a=b", "--file", "f.txt")

    assert received[0][2]["streams"][0]["stream"]["note"] == "a=b"


def test_missing_file_is_skipped_without_failing_the_job(tmp_path, loki):
    url, received = loki

    proc = _push(tmp_path, url, "--file", "does-not-exist.log")

    assert proc.returncode == 0 and "not found" in proc.stdout
    assert received == []


def test_unreachable_loki_fails(tmp_path):
    (tmp_path / "f.txt").write_text("x")

    proc = run_script("loki_push.py", "--file", "f.txt", cwd=tmp_path,
                      env=clean_env(LOKI_URL="http://127.0.0.1:9"), check=False)

    assert proc.returncode != 0
