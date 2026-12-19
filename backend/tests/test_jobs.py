from app.models.pipeline import DEFAULT_STAGES


def test_recruiter_creates_job_with_default_pipeline(client, recruiter, job):
    stages = client.get(f"/api/applications/job/{job['id']}/stages").json()
    assert [s["name"] for s in stages] == DEFAULT_STAGES
    assert job["status"] == "open"


def test_custom_pipeline_stages(client, recruiter):
    res = client.post(
        "/api/jobs",
        json={"title": "QA", "description": "Test things", "pipeline_stages": ["Applied", "Call", "Hired"]},
        headers=recruiter,
    )
    stages = client.get(f"/api/applications/job/{res.json()['id']}/stages").json()
    assert [s["name"] for s in stages] == ["Applied", "Call", "Hired"]


def test_candidate_cannot_post_job(client, candidate):
    res = client.post("/api/jobs", json={"title": "x", "description": "y"}, headers=candidate)
    assert res.status_code == 403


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


def test_open_jobs_and_my_jobs(client, recruiter, candidate, job):
    assert [j["id"] for j in client.get("/api/jobs").json()] == [job["id"]]
    assert [j["id"] for j in client.get("/api/jobs/mine", headers=recruiter).json()] == [job["id"]]
    assert client.get("/api/jobs/mine", headers=candidate).status_code == 403


def test_job_lists_include_stats_for_recruiter_and_company_for_candidates(client, recruiter, candidate, job):
    from .conftest import apply

    apply(client, candidate, job["id"])
    mine = client.get("/api/jobs/mine", headers=recruiter).json()[0]
    assert mine["application_count"] == 1
    assert mine["linkedin_status"] == "posted"

    public = client.get("/api/jobs").json()[0]
    assert "application_count" not in public  # recruiter-only stat
    assert "company_name" in public
