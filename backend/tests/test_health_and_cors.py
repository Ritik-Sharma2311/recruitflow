def test_health_reports_clamav_up(client):
    res = client.get("/health")
    assert res.json() == {
        "status": "ok",
        "database": "up", "service": "RecruitFlow",
        "scan_mode": "clamav",
        "scanner": "up",
        "clamav": "up",
    }


def test_health_reports_clamav_down(client, fake_clamd):
    fake_clamd.error = ConnectionRefusedError("clamd down")
    body = client.get("/health").json()
    assert body["status"] == "degraded"
    assert body["scanner"] == "down"
    assert body["clamav"] == "down"


def test_health_in_s3_mode(client, s3_mode):
    body = client.get("/health").json()
    assert body == {"status": "ok", "database": "up", "service": "RecruitFlow", "scan_mode": "s3", "scanner": "up"}

    s3_mode.bucket_ok = False
    body = client.get("/health").json()
    assert body["status"] == "degraded"
    assert body["scanner"] == "down"


def test_cors_exposes_content_disposition(client):
    res = client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert res.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "content-disposition" in res.headers["access-control-expose-headers"].lower()
