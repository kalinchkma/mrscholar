import pytest
from fastapi.testclient import TestClient

from mrscholar_backend.app import create_app
from mrscholar_backend.config import Settings

TOKEN = "test-token-123"


@pytest.fixture(autouse=True)
def _no_university_seed(tmp_path_factory, monkeypatch):
    """Most tests assume an empty universities table; seed tests set MRSCHOLAR_SEED_DIR."""
    monkeypatch.setenv("MRSCHOLAR_SEED_DIR", str(tmp_path_factory.mktemp("noseed")))


@pytest.fixture(autouse=True)
def _no_builtin_sources(monkeypatch):
    """Most tests assume an empty sources table; builtin-source tests delete this variable."""
    monkeypatch.setenv("MRSCHOLAR_SKIP_BUILTIN_SOURCES", "1")


@pytest.fixture
def api(tmp_path):
    """TestClient with the bearer token preset."""
    app = create_app(Settings(data_dir=tmp_path / "data", token=TOKEN))
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as c:
        yield c


@pytest.fixture
def anon(tmp_path):
    app = create_app(Settings(data_dir=tmp_path / "anon", token=TOKEN))
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _fresh_job_registry():
    """The job registry is process-wide; start every test with an empty one."""
    from mrscholar_backend import jobs

    jobs.reset()
    yield
