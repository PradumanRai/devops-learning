from app.main import app


def test_home():
    res = app.test_client().get("/")
    assert res.status_code == 200
    assert res.json["message"] == "Hello from CI/CD!"


def test_health():
    res = app.test_client().get("/health")
    assert res.status_code == 200
    assert res.json["status"] == "ok"
