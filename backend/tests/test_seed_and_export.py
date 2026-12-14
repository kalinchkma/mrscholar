import json
import subprocess
import sys
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from mrscholar_backend import seed_dev
from mrscholar_backend.app import create_app
from mrscholar_backend.config import Settings

BACKEND = Path(__file__).resolve().parents[1]


def test_seed_dev_is_deterministic_and_idempotent(tmp_path, capsys):
    for name in ("a", "b"):
        assert seed_dev.main(["--data-dir", str(tmp_path / name), "--today", "2030-06-01"]) == 0
    assert seed_dev.main(["--data-dir", str(tmp_path / "a"), "--today", "2030-06-01"]) == 0
    assert "nothing done" in capsys.readouterr().out

    dumps = []
    for name in ("a", "b"):
        app = create_app(Settings(data_dir=tmp_path / name, token="tok"))
        with TestClient(app, headers={"Authorization": "Bearer tok"}) as c:
            dumps.append(
                {
                    p: c.get(f"/{p}?limit=200").json()["items"]
                    for p in ("universities", "opportunities", "professors", "papers")
                }
                | {"stats": c.get("/stats/summary").json()}
            )
    assert dumps[0] == dumps[1]
    d = dumps[0]
    assert [len(d[k]) for k in ("universities", "opportunities", "professors", "papers")] == [
        5,
        10,
        3,
        3,
    ]
    assert date.fromisoformat("2030-06-01")
    # the collector and the filters use ISO 3166-1 alpha-2 codes
    assert {u["country"] for u in d["universities"]} == {"GB", "CH", "CA", "EE", "JP"}
    assert {o["country"] for o in d["opportunities"]} <= {"GB", "CH", "CA", "EE", "JP"}


def test_export_openapi_script(tmp_path):
    out = tmp_path / "schema.json"
    r = subprocess.run(
        [sys.executable, str(BACKEND / "scripts" / "export_openapi.py"), str(out)],
        capture_output=True,
        text=True,
        cwd=BACKEND,
        check=False,
        env={"PYTHONPATH": str(BACKEND / "src"), "PATH": ""},
    )
    assert r.returncode == 0, r.stderr
    schema = json.loads(out.read_text())
    assert schema["openapi"].startswith("3.")
    for path in ("/opportunities", "/opportunities/closing-soon", "/stats/summary", "/run-log"):
        assert path in schema["paths"]
