"""
CV scanning through a hosted scanning API (CV_SCAN_MODE=api).

The provider is replaced by an httpx mock transport. The rule under test is
the same as everywhere else: a CV is only accepted on an explicit clean
answer, and a scanner that is down, busy or unreadable never means "clean".
"""
from types import SimpleNamespace

import httpx
import pytest

from app.core.config import settings
from app.services import cloud_scan

from .conftest import PDF_BYTES, apply, status_of, upload_dir_files

KEY = "test-key-123"


def clean(request):
    return httpx.Response(200, json={"CleanResult": True, "FoundViruses": None})


def infected(request):
    return httpx.Response(
        200,
        json={"CleanResult": False, "FoundViruses": [{"FileName": "cv.pdf", "VirusName": "Eicar-Test-Signature"}]},
    )


@pytest.fixture
def api_mode(monkeypatch):
    monkeypatch.setattr(settings, "CV_SCAN_MODE", "api")
    monkeypatch.setattr(settings, "CLOUD_SCAN_API_KEY", KEY)
    state = SimpleNamespace(calls=[], handler=clean)

    def route(request):
        state.calls.append(request)
        result = state.handler(request)
        if isinstance(result, Exception):
            raise result
        return result

    transport = httpx.MockTransport(route)
    monkeypatch.setattr(cloud_scan, "_http_client", lambda: httpx.Client(transport=transport))
    state.respond = lambda handler: setattr(state, "handler", handler)
    return state


def test_clean_cv_is_accepted_and_saved(client, recruiter, candidate, job, api_mode):
    res = apply(client, candidate, job["id"])
    assert res.status_code == 201, res.text
    body = res.json()
    assert status_of(client, recruiter, job["id"], body["id"]) == "clean"  # scanned before it was saved
    assert len(upload_dir_files()) == 1

    download = client.get(f"/api/applications/{body['id']}/cv", headers=recruiter)
    assert download.status_code == 200
    assert download.content == PDF_BYTES


def test_request_sent_to_the_provider(client, candidate, job, api_mode):
    apply(client, candidate, job["id"])
    [request] = api_mode.calls
    assert request.method == "POST"
    assert str(request.url) == "https://api.cloudmersive.com/virus/scan/file"
    assert request.headers["Apikey"] == KEY
    assert request.headers["content-type"].startswith("multipart/form-data")
    body = request.read()
    assert b'name="inputFile"' in body
    assert b'filename="cv.pdf"' in body
    assert PDF_BYTES in body


def test_infected_cv_is_rejected(client, recruiter, candidate, job, api_mode):
    api_mode.respond(infected)
    res = apply(client, candidate, job["id"])
    assert res.status_code == 400
    assert "malware" in res.json()["detail"]
    assert "Eicar-Test-Signature" in res.json()["detail"]
    assert upload_dir_files() == []
    assert client.get(f"/api/applications/job/{job['id']}", headers=recruiter).json() == []


def test_contradictory_clean_reply_is_rejected(client, candidate, job, api_mode):
    api_mode.respond(lambda r: httpx.Response(200, json={
        "CleanResult": True, "FoundViruses": [{"FileName": "cv.pdf", "VirusName": "Some.Virus"}],
    }))
    assert apply(client, candidate, job["id"]).status_code == 400
    assert upload_dir_files() == []


def test_not_configured_is_refused_without_calling_the_provider(client, candidate, job, api_mode, monkeypatch):
    monkeypatch.setattr(settings, "CLOUD_SCAN_API_KEY", "")
    res = apply(client, candidate, job["id"])
    assert res.status_code == 503
    assert "isn't configured" in res.json()["detail"]
    assert api_mode.calls == []
    assert upload_dir_files() == []


@pytest.mark.parametrize("status", [401, 403, 429, 500, 502])
def test_provider_errors_refuse_the_upload(client, candidate, job, api_mode, status):
    api_mode.respond(lambda r: httpx.Response(status, text="nope"))
    res = apply(client, candidate, job["id"])
    assert res.status_code == 503
    assert KEY not in res.text  # the API key never leaks into a response
    assert upload_dir_files() == []


@pytest.mark.parametrize("error", [httpx.ConnectTimeout("slow"), httpx.ConnectError("down")])
def test_unreachable_provider_refuses_the_upload(client, candidate, job, api_mode, error):
    api_mode.respond(lambda r: error)
    res = apply(client, candidate, job["id"])
    assert res.status_code == 503
    assert "unreachable" in res.json()["detail"]
    assert upload_dir_files() == []


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(200, text="<html>not json</html>"),
        httpx.Response(200, json={}),
        httpx.Response(200, json={"CleanResult": "true"}),  # a string is not a clean verdict
        httpx.Response(200, json={"CleanResult": None}),
        httpx.Response(200, json=["CleanResult"]),
    ],
)
def test_unreadable_verdict_is_never_clean(client, candidate, job, api_mode, reply):
    api_mode.respond(lambda r: reply)
    res = apply(client, candidate, job["id"])
    assert res.status_code == 400
    assert "could not be scanned" in res.json()["detail"]
    assert upload_dir_files() == []


def test_bad_files_never_reach_the_provider(client, candidate, job, api_mode):
    res = apply(client, candidate, job["id"], b"MZ\x90\x00fake-exe", "application/pdf", "resume.pdf")
    assert res.status_code == 400
    assert api_mode.calls == []


def test_health_in_api_mode(client, api_mode, monkeypatch):
    assert client.get("/health").json() == {
        "status": "ok", "database": "up", "service": "RecruitFlow", "scan_mode": "api", "scanner": "up",
    }
    monkeypatch.setattr(settings, "CLOUD_SCAN_API_KEY", "")
    body = client.get("/health").json()
    assert body["status"] == "degraded"
    assert body["scanner"] == "down"
    assert api_mode.calls == []  # health never spends the provider's quota
