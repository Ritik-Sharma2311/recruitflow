"""
Leads from comments on a job's LinkedIn post: demo (mock), real API, pasted.
"""
import httpx
import pytest

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.linkedin import LinkedInPost
from app.services import linkedin_comments

from .conftest import applicants_of, auth_header


def comments_of(client, recruiter):
    return [a for a in client.get("/api/inbox", headers=recruiter).json() if a["source"] == "linkedin_comment"]


def sync(client, recruiter, job):
    return client.post(f"/api/jobs/{job['id']}/linkedin/comments/sync", headers=recruiter)


def make_post_real(external_id="urn:li:share:123", mode="api"):
    db = SessionLocal()
    try:
        post = db.query(LinkedInPost).one()
        post.mode, post.external_id = mode, external_id
        db.commit()
    finally:
        db.close()


# -------------------------------------------------------------------- mock


def test_mock_comments_become_leads_marked_as_demo(client, recruiter, job):
    res = sync(client, recruiter, job)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["source"] == "mock" and body["created"] == 4
    assert "mock mode" in body["message"]

    leads = comments_of(client, recruiter)
    assert len(leads) == 4 and all(l["is_demo"] for l in leads)
    anita = next(l for l in leads if l["candidate_name"] == "Anita Verma")
    assert anita["candidate_email"] == "anita.verma@example.com"  # pulled out of the comment text
    assert anita["applicant_phone"] == "+91 98765 43210"
    assert anita["linkedin_url"] == "https://www.linkedin.com/in/anita-verma-demo"
    assert "Interested!" in anita["cover_note"]
    assert anita["has_cv"] is False and anita["current_stage_name"] == "Applied"
    priya = next(l for l in leads if l["candidate_name"] == "Priya Nair")
    assert priya["candidate_email"] is None  # nothing to extract; the comment is all we have


def test_syncing_again_adds_nothing_new(client, recruiter, job):
    sync(client, recruiter, job)
    second = sync(client, recruiter, job).json()
    assert second["created"] == 0 and second["duplicates"] == 4
    assert len(applicants_of(client, recruiter, job["id"])) == 4


def test_commenter_who_already_applied_is_not_duplicated(client, recruiter, job):
    from .conftest import apply, applicant

    apply(client, applicant("anita.verma@example.com"), job["id"], content=None)
    body = sync(client, recruiter, job).json()
    assert body["created"] == 3 and body["duplicates"] == 1


def test_no_published_post_means_no_comments(client, recruiter, monkeypatch):
    monkeypatch.setattr(settings, "LINKEDIN_MODE", "off")
    job = client.post("/api/jobs", json={"title": "QA", "description": "Test"}, headers=recruiter).json()
    res = sync(client, recruiter, job)
    assert res.status_code == 409 and "hasn't been published" in res.json()["detail"]


def test_only_the_job_owner_can_sync(client, recruiter, job):
    other = auth_header(client, "rec2@example.com", "recruiter")
    assert sync(client, other, job).status_code == 404
    assert client.post(f"/api/jobs/{job['id']}/linkedin/comments/sync").status_code == 401


# --------------------------------------------------------------- real API


def fake_linkedin(monkeypatch, handler):
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(linkedin_comments, "http_client", lambda: httpx.Client(transport=transport))


@pytest.fixture
def real_post(client, recruiter, job, monkeypatch):
    monkeypatch.setattr(settings, "LINKEDIN_ACCESS_TOKEN", "token-abc")
    monkeypatch.setattr(settings, "LINKEDIN_AUTHOR_TYPE", "person")
    make_post_real()
    return job


def test_real_comments_are_read_from_linkedin(client, recruiter, real_post, monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"elements": [
            {"actor": "urn:li:person:abc", "commentUrn": "urn:li:comment:(urn:li:share:123,1)", "id": "1",
             "message": {"text": "Count me in, mail me at fan@example.com"}, "created": {"time": 1700000000000}},
            {"actor": "urn:li:person:def", "commentUrn": "urn:li:comment:(urn:li:share:123,2)", "id": "2",
             "message": {"text": "   "}},
        ], "paging": {"total": 2}})

    fake_linkedin(monkeypatch, handler)
    body = sync(client, recruiter, real_post).json()
    assert body["source"] == "api" and body["created"] == 1  # the blank comment is dropped

    [request] = seen
    assert str(request.url).startswith("https://api.linkedin.com/rest/socialActions/urn%3Ali%3Ashare%3A123/comments")
    assert request.headers["Authorization"] == "Bearer token-abc"
    assert request.headers["X-Restli-Protocol-Version"] == "2.0.0"
    assert request.headers["LinkedIn-Version"]

    [lead] = comments_of(client, recruiter)
    assert lead["candidate_name"] == "LinkedIn member"  # LinkedIn gives only an anonymous ID
    assert lead["candidate_email"] == "fan@example.com"
    assert lead["is_demo"] is False


def test_author_own_comments_are_skipped(client, recruiter, real_post, monkeypatch):
    monkeypatch.setattr(settings, "LINKEDIN_AUTHOR_TYPE", "organization")
    monkeypatch.setattr(settings, "LINKEDIN_ORGANIZATION_ID", "999")
    fake_linkedin(monkeypatch, lambda r: httpx.Response(200, json={"elements": [
        {"actor": "urn:li:organization:999", "id": "1", "message": {"text": "Thanks for the interest!"}},
        {"actor": "urn:li:person:abc", "id": "2", "message": {"text": "Interested"}},
    ]}))
    assert sync(client, recruiter, real_post).json()["created"] == 1


@pytest.mark.parametrize("status", [401, 403])
def test_missing_permission_is_explained_not_hidden(client, recruiter, real_post, monkeypatch, status):
    fake_linkedin(monkeypatch, lambda r: httpx.Response(status, json={"message": "Not enough permissions"}))
    res = sync(client, recruiter, real_post)
    assert res.status_code == 409
    assert "r_member_social_feed" in res.json()["detail"] and "Paste comments" in res.json()["detail"]
    assert comments_of(client, recruiter) == []


def test_post_without_comments_is_not_an_error(client, recruiter, real_post, monkeypatch):
    fake_linkedin(monkeypatch, lambda r: httpx.Response(404, json={}))
    assert sync(client, recruiter, real_post).json()["created"] == 0


@pytest.mark.parametrize("handler", [
    lambda r: httpx.Response(500, text="boom"),
    lambda r: (_ for _ in ()).throw(httpx.ConnectError("down")),
    lambda r: httpx.Response(200, text="<html>"),
])
def test_linkedin_trouble_is_reported(client, recruiter, real_post, monkeypatch, handler):
    fake_linkedin(monkeypatch, handler)
    assert sync(client, recruiter, real_post).status_code == 409


def test_old_api_version_falls_back(client, recruiter, real_post, monkeypatch):
    versions = []

    def handler(request):
        versions.append(request.headers["LinkedIn-Version"])
        if len(versions) == 1:
            return httpx.Response(426, text="NONEXISTENT_VERSION")
        return httpx.Response(200, json={"elements": []})

    fake_linkedin(monkeypatch, handler)
    assert sync(client, recruiter, real_post).status_code == 200
    assert len(versions) == 2 and versions[0] != versions[1]


def test_pagination_reads_every_page(client, recruiter, real_post, monkeypatch):
    def handler(request):
        start = int(request.url.params["start"])
        elements = [{"actor": f"urn:li:person:{start + i}", "id": f"{start + i}", "message": {"text": f"c{start + i}"}}
                    for i in range(50 if start == 0 else 3)]
        return httpx.Response(200, json={"elements": elements, "paging": {"total": 53}})

    fake_linkedin(monkeypatch, handler)
    assert sync(client, recruiter, real_post).json()["created"] == 53


def test_connected_recruiter_token_is_used(client, recruiter, job, monkeypatch):
    from app.core.crypto import encrypt
    from app.models.linkedin import LinkedInConnection
    from app.models.user import User

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == "rec@example.com").one()
        db.add(LinkedInConnection(user_id=user.id, member_id="me123", name="Rec", access_token_encrypted=encrypt("per-user-token")))
        db.commit()
    finally:
        db.close()
    make_post_real(mode="profile")
    tokens = []

    def handler(request):
        tokens.append(request.headers["Authorization"])
        return httpx.Response(200, json={"elements": [
            {"actor": "urn:li:person:me123", "id": "9", "message": {"text": "my own comment"}},
            {"actor": "urn:li:person:other", "id": "10", "message": {"text": "hello"}},
        ]})

    fake_linkedin(monkeypatch, handler)
    assert sync(client, recruiter, job).json()["created"] == 1
    assert tokens == ["Bearer per-user-token"]


# ----------------------------------------------------------------- pasted


def import_text(client, recruiter, job, text):
    return client.post(f"/api/jobs/{job['id']}/linkedin/comments/import", json={"text": text}, headers=recruiter)


def test_pasted_comments_work_without_any_linkedin_permission(client, recruiter, job):
    text = (
        "Sneha Rao | https://www.linkedin.com/in/sneha-rao | Very interested, sneha@example.com, +91 90000 11111\n"
        "\n"
        "Arjun K | Happy to apply, will send my CV\n"
        "Just a comment with no name"
    )
    body = import_text(client, recruiter, job, text).json()
    assert body["created"] == 3 and body["source"] == "manual"
    leads = {l["candidate_name"]: l for l in comments_of(client, recruiter)}
    assert leads["Sneha Rao"]["linkedin_url"] == "https://www.linkedin.com/in/sneha-rao"
    assert leads["Sneha Rao"]["candidate_email"] == "sneha@example.com"
    assert leads["Arjun K"]["candidate_email"] is None
    assert "LinkedIn member" in leads and not any(l["is_demo"] for l in leads.values())


def test_pasting_the_same_comments_twice_adds_nothing(client, recruiter, job):
    import_text(client, recruiter, job, "Sneha | hello there")
    assert import_text(client, recruiter, job, "Sneha | hello there").json()["created"] == 0


def test_empty_paste_is_refused_and_only_owners_can_paste(client, recruiter, job):
    assert import_text(client, recruiter, job, "\n \n").status_code == 400
    other = auth_header(client, "rec2@example.com", "recruiter")
    assert import_text(client, other, job, "A | b").status_code == 404


def test_a_bad_profile_link_in_a_paste_is_dropped_not_stored(client, recruiter, job):
    import_text(client, recruiter, job, "Eve | https://evil.example.com/in/eve | hi")
    assert comments_of(client, recruiter)[0]["linkedin_url"] is None


def test_contact_extraction():
    from app.services.intake import extract_contacts

    found = extract_contacts("mail a.b+c@x.co.in, call 098765 43210 or visit https://in.linkedin.com/in/some-one/")
    assert found["email"] == "a.b+c@x.co.in"
    assert found["linkedin_url"] == "https://www.linkedin.com/in/some-one"
    assert "98765" in found["phone"]
    assert extract_contacts("nothing here") == {}


def test_an_unreadable_linkedin_token_is_explained_not_a_500(client, recruiter, job):
    from app.db.session import SessionLocal
    from app.models.linkedin import LinkedInConnection, LinkedInPost
    from app.models.user import User

    db = SessionLocal()
    user = db.query(User).one()
    db.add(LinkedInConnection(user_id=user.id, member_id="m1", access_token_encrypted="garbage"))
    db.query(LinkedInPost).update({"mode": "profile"})
    db.commit()
    db.close()
    res = client.post(f"/api/jobs/{job['id']}/linkedin/comments/sync", headers=recruiter)
    assert res.status_code == 409 and "Reconnect" in res.json()["detail"]


def test_a_commenter_can_still_apply_on_the_form(client, recruiter, job):
    from .conftest import apply, applicants_of

    client.post(f"/api/jobs/{job['id']}/linkedin/comments/import",
                json={"text": "Ravi | Interested, ravi@example.com"}, headers=recruiter)
    who = {"full_name": "Ravi Kumar", "email": "ravi@example.com"}
    assert apply(client, who, job["id"]).status_code == 201
    [row] = applicants_of(client, recruiter, job["id"])
    assert row["has_cv"] and row["source"] == "website" and row["candidate_name"] == "Ravi Kumar"
    assert "Interested" in row["cover_note"]
    assert apply(client, who, job["id"]).status_code == 400  # a second form submission is still refused


def test_the_same_pasted_text_works_on_two_jobs(client, recruiter, job):
    other = client.post("/api/jobs", json={"title": "Designer", "description": "d"}, headers=recruiter).json()

    def paste(job_id, text):
        return client.post(f"/api/jobs/{job_id}/linkedin/comments/import", json={"text": text}, headers=recruiter).json()

    assert paste(job["id"], "Sam | Interested")["created"] == 1
    assert paste(other["id"], "Sam | Interested")["created"] == 1
    assert paste(other["id"], "Sam | Interested")["created"] == 0
    assert paste(job["id"], "Interested\nInterested")["created"] == 2
