from app.models.pipeline import DEFAULT_STAGES


def test_recruiter_creates_job_with_default_pipeline(client, recruiter, job):
    stages = client.get(f"/api/applications/job/{job['id']}/stages", headers=recruiter).json()
    assert [s["name"] for s in stages] == DEFAULT_STAGES
    assert job["status"] == "open"


def test_custom_pipeline_stages(client, recruiter):
    res = client.post(
        "/api/jobs",
        json={"title": "QA", "description": "Test things", "pipeline_stages": ["Applied", "Call", "Hired"]},
        headers=recruiter,
    )
    stages = client.get(f"/api/applications/job/{res.json()['id']}/stages", headers=recruiter).json()
    assert [s["name"] for s in stages] == ["Applied", "Call", "Hired"]


def test_posting_a_job_needs_a_recruiter_login(client):
    res = client.post("/api/jobs", json={"title": "x", "description": "y"})
    assert res.status_code == 401


def test_job_from_template(client, recruiter):
    template = client.post(
        "/api/job-templates",
        json={
            "name": "LinkedIn style",
            "source": "linkedin",
            "title_template": "Senior Engineer",
            "description_template": "About the role...",
        },
        headers=recruiter,
    ).json()
    assert client.get("/api/job-templates", headers=recruiter).json()[0]["id"] == template["id"]

    res = client.post(
        "/api/jobs",
        json={"title": "", "description": "", "template_id": template["id"]},
        headers=recruiter,
    )
    assert res.status_code == 201
    assert res.json()["title"] == "Senior Engineer"
    assert res.json()["description"] == "About the role..."


def test_open_jobs_and_my_jobs(client, recruiter, job):
    assert [j["id"] for j in client.get("/api/jobs").json()] == [job["id"]]
    assert [j["id"] for j in client.get("/api/jobs/mine", headers=recruiter).json()] == [job["id"]]
    assert client.get("/api/jobs/mine").status_code == 401


def test_job_lists_include_stats_for_recruiter_and_company_for_the_public(client, recruiter, candidate, job):
    from .conftest import apply

    apply(client, candidate, job["id"])
    mine = client.get("/api/jobs/mine", headers=recruiter).json()[0]
    assert mine["application_count"] == 1
    assert mine["linkedin_status"] == "posted"

    public = client.get("/api/jobs").json()[0]
    assert "application_count" not in public  # recruiter-only stat
    assert "company_name" in public


def test_closing_a_job_hides_it_and_stops_applications(client, recruiter, job):
    from .conftest import applicant, apply, applicants_of, auth_header

    apply(client, applicant("a@example.com"), job["id"], content=None)
    other = auth_header(client, "other@example.com", "recruiter")
    assert client.patch(f"/api/jobs/{job['id']}", json={"status": "closed"}, headers=other).status_code == 404
    assert client.patch(f"/api/jobs/{job['id']}", json={"status": "closed"}, headers=recruiter).json()["status"] == "closed"
    assert client.get("/api/jobs").json() == []
    assert apply(client, applicant("b@example.com"), job["id"], content=None).status_code == 404
    assert len(applicants_of(client, recruiter, job["id"])) == 1
    assert client.patch(f"/api/jobs/{job['id']}", json={"status": "open"}, headers=recruiter).status_code == 200
    assert apply(client, applicant("b@example.com"), job["id"], content=None).status_code == 201


def test_job_details_and_stages_are_for_the_owner_only(client, recruiter, job):
    from .conftest import auth_header

    other = auth_header(client, "other@example.com", "recruiter")
    for url in (f"/api/jobs/{job['id']}", f"/api/applications/job/{job['id']}/stages"):
        assert client.get(url).status_code == 401
        assert client.get(url, headers=other).status_code == 404
    assert client.get(f"/api/analytics/jobs/{job['id']}/funnel", headers=other).status_code == 404


def test_blank_titles_and_stage_names_are_refused(client, recruiter):
    for body in ({"title": "  ", "description": "d"}, {"title": "t", "description": ""},
                 {"title": "t", "description": "d", "pipeline_stages": ["Applied", " "]}):
        assert client.post("/api/jobs", json=body, headers=recruiter).status_code in (400, 422), body


def test_health_reports_the_database(client):
    assert client.get("/health").json()["database"] == "up"


def test_a_date_range_is_not_a_phone_number():
    from app.services.intake import extract_contacts

    assert "phone" not in extract_contacts("Worked there 2019 - 2023 as a developer")
    assert extract_contacts("Call +91 98765 43210")["phone"] == "+91 98765 43210"
