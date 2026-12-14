import datetime as dt
import gzip
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest
from sqlmodel import Session

from mrscholar_backend.config import Settings
from mrscholar_backend.db import create_db_engine, init_db
from mrscholar_backend.models import Opportunity, OpportunityDeadline, OpportunitySource, Source

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build_datapack.py"
NOW = dt.datetime(2026, 12, 14, 3, 0, tzinfo=dt.UTC)


@pytest.fixture(scope="module")
def datapack():
    spec = importlib.util.spec_from_file_location("build_datapack", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["build_datapack"] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def data_dir(tmp_path):
    d = tmp_path / "data"
    eng = create_db_engine(Settings(data_dir=d, token="t"))
    init_db(eng)
    with Session(eng) as s:
        src = Source(url="https://example.org/s", kind="scholarship", name="Example", fail_count=3)
        s.add(src)
        s.flush()
        opp = Opportunity(
            title="Example Scholarship",
            type="scholarship",
            fields=["physics"],
            fee_waiver=True,
            extracted_evidence={"deadline": "1 Mar"},
        )
        s.add(opp)
        s.flush()
        s.add(OpportunityDeadline(opportunity_id=opp.id, date=dt.date(2027, 3, 1), round="main"))
        s.add(OpportunitySource(opportunity_id=opp.id, source_id=src.id, found_url="https://e/x"))
        s.commit()
    eng.dispose()
    return d


def test_build_writes_pack_manifest_and_checksum(datapack, data_dir, tmp_path):
    out = tmp_path / "out"
    manifest = datapack.build(data_dir, out, now=NOW)

    assert manifest["version"] == "2026.12.14"
    assert manifest["counts"] == {
        "opportunities": 1,
        "deadlines": 1,
        "sources": 1,
        "opportunity_sources": 1,
    }
    pack = out / manifest["file"]
    assert hashlib.sha256(pack.read_bytes()).hexdigest() == manifest["sha256"]
    assert (out / f"{manifest['file']}.sha256").read_text().split()[0] == manifest["sha256"]
    assert json.loads((out / "manifest.json").read_text()) == manifest

    data = json.loads(gzip.decompress(pack.read_bytes()))
    opp = data["opportunities"][0]
    assert opp["title"] == "Example Scholarship"
    assert opp["fields"] == ["physics"]
    assert opp["fee_waiver"] is True
    assert opp["extracted_evidence"] == {"deadline": "1 Mar"}
    assert data["deadlines"][0]["date"] == "2027-03-01"
    assert "fail_count" not in data["sources"][0]


def test_build_is_deterministic(datapack, data_dir, tmp_path):
    a = datapack.build(data_dir, tmp_path / "a", now=NOW)
    b = datapack.build(data_dir, tmp_path / "b", now=NOW)
    assert a["sha256"] == b["sha256"]


def test_main_missing_database(datapack, tmp_path, capsys):
    code = datapack.main(["--data-dir", str(tmp_path / "none"), "--out-dir", str(tmp_path / "o")])
    assert code == 2
    assert "no database" in capsys.readouterr().err
