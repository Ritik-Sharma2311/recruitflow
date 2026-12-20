import io
import os
import tempfile
import zipfile

import pytest

# Point settings at a throwaway SQLite DB and upload dir *before* the app
# (and its settings object) is imported.
_TMP = tempfile.mkdtemp(prefix="recruitflow-tests-")
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TMP, 'test.db')}"
os.environ["CV_UPLOAD_DIR"] = os.path.join(_TMP, "cvs")
os.environ["SECRET_KEY"] = "test-secret-key"
os.environ["LINKEDIN_MODE"] = "mock"
os.environ["LINKEDIN_MOCK_DELAY_SECONDS"] = "0"
# Tests must not pick up real LinkedIn credentials from a local backend/.env.
for _name in ("LINKEDIN_CLIENT_ID", "LINKEDIN_CLIENT_SECRET", "LINKEDIN_ACCESS_TOKEN", "LINKEDIN_ORGANIZATION_ID"):
    os.environ[_name] = ""
os.environ["LINKEDIN_AUTHOR_TYPE"] = "organization"
os.environ["LINKEDIN_VISIBILITY"] = "CONNECTIONS"

import clamd  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.api.auth import limiter  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.db.session import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


class FakeClamd:
    """Stands in for clamd.ClamdNetworkSocket. Set `reply` / `error` per test."""

    reply = {"stream": ("OK", None)}
    error = None
    scanned = []

    def __init__(self, host=None, port=None, timeout=None):
        if FakeClamd.error:
            raise FakeClamd.error

    def instream(self, buff):
        FakeClamd.scanned.append(buff.read())
        return FakeClamd.reply

    def ping(self):
        return "PONG"


@pytest.fixture(autouse=True)
def fake_clamd(monkeypatch):
    FakeClamd.reply = {"stream": ("OK", None)}
    FakeClamd.error = None
    FakeClamd.scanned = []
    monkeypatch.setattr(clamd, "ClamdNetworkSocket", FakeClamd)
    return FakeClamd


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


@pytest.fixture(autouse=True)
def no_rate_limit():
    # Most tests log in many times; the rate limit has its own test.
    limiter.enabled = False
    limiter.reset()
    yield
    limiter.enabled = True


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def upload_dir_files():
    if not os.path.isdir(settings.CV_UPLOAD_DIR):
        return []
    return os.listdir(settings.CV_UPLOAD_DIR)


@pytest.fixture(autouse=True)
def clean_uploads():
    for name in upload_dir_files():
        os.remove(os.path.join(settings.CV_UPLOAD_DIR, name))
    yield


def signup(client, email, role, password="password123"):
    res = client.post(
        "/api/auth/signup",
        json={"email": email, "full_name": email.split("@")[0], "password": password, "role": role},
    )
    assert res.status_code == 201, res.text
    return res.json()


def login(client, email, password="password123"):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def auth_header(client, email, role):
    signup(client, email, role)
    token = login(client, email).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def recruiter(client):
    return auth_header(client, "rec@example.com", "recruiter")


@pytest.fixture
def candidate(client):
    return auth_header(client, "cand@example.com", "candidate")


@pytest.fixture
def job(client, recruiter):
    res = client.post(
        "/api/jobs",
        json={"title": "Backend Engineer", "description": "Build APIs", "location": "Remote"},
        headers=recruiter,
    )
    assert res.status_code == 201, res.text
    return res.json()


PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def make_zip(names):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for name in names:
            archive.writestr(name, "<xml/>")
    return buf.getvalue()


def apply(client, headers, job_id, content=PDF_BYTES, content_type="application/pdf", filename="cv.pdf"):
    return client.post(
        "/api/applications",
        data={"job_id": job_id, "cover_note": "Hello"},
        files={"cv": (filename, content, content_type)},
        headers=headers,
    )
