import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest

TOKEN = "proc-token"


def start(data_dir, *extra, token=TOKEN):
    env = {k: v for k, v in os.environ.items() if k != "MRSCHOLAR_TOKEN"}
    if token is not None:
        env["MRSCHOLAR_TOKEN"] = token
    return subprocess.Popen(
        [sys.executable, "-m", "mrscholar_backend", "--data-dir", str(data_dir), *extra],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )


def get(port, token):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/health")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    return urllib.request.urlopen(req, timeout=5)  # noqa: S310


def test_ready_line_health_and_stdin_eof_shutdown(tmp_path):
    p = start(tmp_path / "d")
    try:
        line = p.stdout.readline()
        msg = json.loads(line)
        assert msg["event"] == "ready"
        assert line.strip() == json.dumps(msg, separators=(",", ":")).encode()
        port = msg["port"]
        assert port > 0
        assert json.load(get(port, TOKEN))["status"] == "ok"
        with pytest.raises(urllib.error.HTTPError) as e:
            get(port, None)
        assert e.value.code == 401
        assert (tmp_path / "d" / "mrscholar.sqlite").exists()
        assert (tmp_path / "d" / "logs" / "backend.log").exists()
        p.stdin.close()
        t0 = time.time()
        assert p.wait(timeout=5) == 0
        assert time.time() - t0 < 3
    finally:
        if p.poll() is None:
            p.kill()
        p.wait()
        for s in (p.stdout, p.stderr):
            s.close()


def test_no_stdin_watch_survives_eof(tmp_path):
    p = start(tmp_path / "d", "--no-stdin-watch")
    try:
        assert json.loads(p.stdout.readline())["event"] == "ready"
        p.stdin.close()
        time.sleep(1)
        assert p.poll() is None
    finally:
        p.kill()
        p.wait()
        for s in (p.stdout, p.stderr):
            s.close()


@pytest.mark.parametrize("token", [None, "", "   "])
def test_refuses_missing_or_empty_token(tmp_path, token):
    p = start(tmp_path / "d", token=token)
    out, err = p.communicate(timeout=10)
    assert p.returncode != 0
    assert out == b""
    assert b"MRSCHOLAR_TOKEN" in err


def test_data_dir_is_a_file(tmp_path):
    f = tmp_path / "afile"
    f.write_text("x")
    p = start(f)
    out, err = p.communicate(timeout=10)
    assert p.returncode != 0
    assert out == b""
    assert b"not a directory" in err
    assert b"Traceback" not in err
