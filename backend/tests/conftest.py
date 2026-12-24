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
os.environ["SECRET_KEY"] = "test-secret-key-0123456789-abcdefghij"
os.environ["LINKEDIN_MODE"] = "mock"
# Most tests exercise the ClamAV-on-local-disk path; the S3 tests switch mode
# through the `s3_mode` fixture.
os.environ["CV_SCAN_MODE"] = "clamav"
os.environ["LINKEDIN_MOCK_DELAY_SECONDS"] = "0"
# Tests must not pick up real LinkedIn credentials from a local backend/.env.
for _name in ("LINKEDIN_CLIENT_ID", "LINKEDIN_CLIENT_SECRET", "LINKEDIN_ACCESS_TOKEN", "LINKEDIN_ORGANIZATION_ID"):
    os.environ[_name] = ""
os.environ["CLOUD_SCAN_API_KEY"] = ""  # never pick up a real key from a local .env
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


class FakeS3:
    """Stands in for the boto3 S3 client, including GuardDuty's scan-result tag."""

    def __init__(self):
        self.objects = {}
        self.tags = {}
        self.put_calls = []
        self.fail_put = None
        self.fail_tagging = None
        self.bucket_ok = True
        self.auto_scan_result = None  # tag to apply at upload time, if any

    @staticmethod
    def _client_error(code, operation):
        from botocore.exceptions import ClientError

        return ClientError({"Error": {"Code": code, "Message": code}}, operation)

    def put_object(self, **kwargs):
        if self.fail_put:
            raise self.fail_put
        self.put_calls.append(kwargs)
        self.objects[kwargs["Key"]] = kwargs["Body"]
        if self.auto_scan_result:
            self.tags[kwargs["Key"]] = self.auto_scan_result

    def get_object(self, Bucket, Key):
        if Key not in self.objects:
            raise self._client_error("NoSuchKey", "GetObject")
        return {"Body": io.BytesIO(self.objects[Key])}

    def get_object_tagging(self, Bucket, Key):
        if self.fail_tagging:
            raise self.fail_tagging
        if Key not in self.objects:
            raise self._client_error("NoSuchKey", "GetObjectTagging")
        tag_set = []
        if Key in self.tags:
            tag_set.append({"Key": "GuardDutyMalwareScanStatus", "Value": self.tags[Key]})
        return {"TagSet": tag_set}

    def delete_object(self, Bucket, Key):
        self.objects.pop(Key, None)

    def head_bucket(self, Bucket):
        if not self.bucket_ok:
            raise self._client_error("404", "HeadBucket")

    def set_scan_result(self, value):
        """Pretend GuardDuty finished scanning every object with this result."""
        for key in self.objects:
            self.tags[key] = value


@pytest.fixture
def fake_s3():
    return FakeS3()


@pytest.fixture
def s3_mode(monkeypatch, fake_s3):
    """Run the app in s3 mode against the fake bucket."""
    from app.services import cv_storage

    monkeypatch.setattr(settings, "CV_SCAN_MODE", "s3")
    monkeypatch.setattr(settings, "S3_BUCKET", "test-bucket")
    monkeypatch.setattr(settings, "S3_CV_PREFIX", "cvs/")
    monkeypatch.setattr(settings, "CV_SCAN_POLL_SECONDS", 0)  # one check, no waiting
    monkeypatch.setattr(cv_storage, "_s3_client", lambda: fake_s3)
    return fake_s3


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


def applicant(email):
    return {"full_name": email.split("@")[0], "email": email}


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
def candidate():
    """An applicant. Applicants have no account: they just fill in the public form."""
    return applicant("cand@example.com")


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


def apply(client, who, job_id, content=PDF_BYTES, content_type="application/pdf", filename="cv.pdf", **fields):
    """Apply through the public form. content=None sends no CV."""
    data = {"full_name": who["full_name"], "email": who["email"], "cover_note": "Hello", **fields}
    files = {"cv": (filename, content, content_type)} if content is not None else None
    return client.post(f"/api/public/jobs/{job_id}/apply", data=data, files=files)


def applicants_of(client, recruiter, job_id):
    return client.get(f"/api/applications/job/{job_id}", headers=recruiter).json()


def status_of(client, recruiter, job_id, application_id):
    return next(a for a in applicants_of(client, recruiter, job_id) if a["id"] == application_id)["cv_scan_status"]
