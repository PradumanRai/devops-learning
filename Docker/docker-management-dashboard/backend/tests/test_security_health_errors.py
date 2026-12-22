from unittest.mock import MagicMock

from docker.errors import APIError, DockerException, NotFound

from app import main


def test_authentication_rejects_missing_and_incorrect_keys(api, docker_client):
    assert api.get("/api/containers").status_code == 401
    response = api.get(
        "/api/containers",
        headers={"Authorization": "Bearer incorrect-dashboard-key"},
    )
    assert response.status_code == 401
    docker_client.containers.list.assert_not_called()


def test_authentication_accepts_existing_bearer_workflow(api, auth_headers, docker_client):
    response = api.get("/api/containers", headers=auth_headers)
    assert response.status_code == 200
    assert response.json() == []
    docker_client.containers.list.assert_called_once_with(all=True)


def test_auth_uses_constant_time_comparison(monkeypatch):
    compare = MagicMock(return_value=True)
    monkeypatch.setattr(main.secrets, "compare_digest", compare)
    main.auth("Bearer some-key")
    compare.assert_called_once_with(b"Bearer some-key", f"Bearer {main.KEY}".encode())


def test_health_is_live_without_checking_docker(api, docker_client):
    docker_client.ping.side_effect = AssertionError("liveness must not call Docker")
    response = api.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    docker_client.ping.assert_not_called()


def test_readiness_reports_docker_connection(api, docker_client):
    response = api.get("/api/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "docker": "connected"}
    docker_client.ping.assert_called_once_with()


def test_readiness_returns_503_during_engine_outage(api, docker_client):
    docker_client.ping.side_effect = DockerException("private socket diagnostic")
    response = api.get("/api/ready")
    assert response.status_code == 503
    assert response.json()["detail"] == "Docker Engine is unavailable"
    assert "private socket diagnostic" not in response.text


def test_docker_api_error_is_sanitized_but_logged(api, auth_headers, docker_client, caplog):
    diagnostic = "sensitive daemon response details"
    docker_client.containers.list.side_effect = APIError(diagnostic)
    response = api.get("/api/containers", headers=auth_headers)
    assert response.status_code == 502
    assert response.json()["detail"] == "Docker operation failed"
    assert diagnostic not in response.text
    assert diagnostic in caplog.text


def test_container_action_conflict_keeps_existing_status_and_sanitizes_error(
    api, auth_headers, docker_client
):
    container = MagicMock()
    container.start.side_effect = APIError("container conflict details")
    docker_client.containers.get.return_value = container
    response = api.post("/api/containers/abc123/start", headers=auth_headers)
    assert response.status_code == 409
    assert response.json()["detail"] == "Docker operation failed"
    assert "container conflict details" not in response.text


def test_not_found_error_is_sanitized(api, auth_headers, docker_client):
    docker_client.containers.get.side_effect = NotFound("private container metadata")
    response = api.post("/api/containers/id-does-not-exist/start", headers=auth_headers)
    assert response.status_code == 404
    assert response.json()["detail"] == "Docker resource not found"
    assert "private container metadata" not in response.text


def test_container_action_uses_mocked_docker_and_preserves_response(api, auth_headers, docker_client):
    container = MagicMock()
    container.short_id = "abc123"
    container.name = "disposable-test"
    container.status = "running"
    docker_client.containers.get.return_value = container
    response = api.post("/api/containers/abc123/start", headers=auth_headers)
    assert response.status_code == 200
    assert response.json() == {
        "id": "abc123",
        "name": "disposable-test",
        "status": "running",
        "action": "start",
    }
    container.start.assert_called_once_with()
    container.reload.assert_called_once_with()
def test_readiness_returns_503_when_docker_ping_is_false(api, docker_client):
    docker_client.ping.return_value = False

    response = api.get("/api/ready")

    assert response.status_code == 503
    assert response.json()["detail"] == "Docker Engine is unavailable"
