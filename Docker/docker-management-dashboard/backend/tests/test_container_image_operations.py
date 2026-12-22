import logging
from unittest.mock import MagicMock

from docker.errors import APIError, DockerException, NotFound
from fastapi.testclient import TestClient

from app import main


def test_container_stop_success_is_mocked_and_audited(api, auth_headers, docker_client, caplog):
    caplog.set_level(logging.INFO, logger=main.logger.name)
    container = MagicMock(short_id="abc123", status="exited")
    container.name = "disposable-test"
    docker_client.containers.get.return_value = container

    response = api.post("/api/containers/abc123/stop", headers=auth_headers)

    assert response.status_code == 200
    assert response.json() == {
        "id": "abc123",
        "name": "disposable-test",
        "status": "exited",
        "action": "stop",
    }
    docker_client.containers.get.assert_called_once_with("abc123")
    container.stop.assert_called_once_with(timeout=10)
    container.reload.assert_called_once_with()
    assert "audit" in caplog.text
    assert "operation=stop outcome=success resource_id=abc123" in caplog.text


def test_container_restart_success_is_mocked_and_audited(api, auth_headers, docker_client, caplog):
    caplog.set_level(logging.INFO, logger=main.logger.name)
    container = MagicMock(short_id="def456", name="restart-me", status="running")
    docker_client.containers.get.return_value = container

    response = api.post("/api/containers/def456/restart", headers=auth_headers)

    assert response.status_code == 200
    assert response.json()["action"] == "restart"
    docker_client.containers.get.assert_called_once_with("def456")
    container.restart.assert_called_once_with(timeout=10)
    container.reload.assert_called_once_with()
    assert "operation=restart outcome=success resource_id=def456" in caplog.text


def test_container_operation_failure_is_sanitized_and_audited(
    api, auth_headers, docker_client, caplog
):
    caplog.set_level(logging.INFO, logger=main.logger.name)
    diagnostic = "private daemon socket and container details"
    container = MagicMock()
    container.stop.side_effect = APIError(diagnostic)
    docker_client.containers.get.return_value = container

    response = api.post("/api/containers/abc123/stop", headers=auth_headers)

    assert response.status_code == 409
    assert response.json() == {"detail": "Docker operation failed"}
    assert diagnostic not in response.text
    assert "operation=stop outcome=failure resource_id=abc123" in caplog.text
    assert diagnostic in caplog.text


def test_successful_image_deletion_is_mocked_and_audited(api, auth_headers, docker_client, caplog):
    caplog.set_level(logging.INFO, logger=main.logger.name)
    response = api.delete("/api/images/sha256:abc123", headers=auth_headers)

    assert response.status_code == 200
    assert response.json() == {"deleted": "sha256:abc123", "status": "success"}
    docker_client.images.remove.assert_called_once_with(
        "sha256:abc123", force=False, noprune=False
    )
    assert "operation=image_delete outcome=success resource_id=sha256:abc123" in caplog.text


def test_image_deletion_when_image_does_not_exist_is_sanitized_and_audited(
    api, auth_headers, docker_client, caplog
):
    caplog.set_level(logging.INFO, logger=main.logger.name)
    diagnostic = "private image metadata"
    docker_client.images.remove.side_effect = NotFound(diagnostic)

    response = api.delete("/api/images/missing-image", headers=auth_headers)

    assert response.status_code == 404
    assert response.json() == {"detail": "Docker resource not found"}
    assert diagnostic not in response.text
    assert "operation=image_delete outcome=failure resource_id=missing-image" in caplog.text


def test_image_deletion_api_error_is_sanitized_and_audited(
    api, auth_headers, docker_client, caplog
):
    caplog.set_level(logging.INFO, logger=main.logger.name)
    diagnostic = "private registry credentials and daemon response"
    docker_client.images.remove.side_effect = APIError(diagnostic)

    response = api.delete("/api/images/sha256:abc123", headers=auth_headers)

    assert response.status_code == 409
    assert response.json() == {"detail": "Docker operation failed"}
    assert diagnostic not in response.text
    assert "operation=image_delete outcome=failure resource_id=sha256:abc123" in caplog.text
    assert diagnostic in caplog.text


def test_readiness_unexpected_exception_does_not_expose_diagnostic(docker_client):
    diagnostic = "private connection string and daemon details"
    docker_client.ping.side_effect = RuntimeError(diagnostic)
    api = TestClient(main.app, raise_server_exceptions=False)

    response = api.get("/api/ready")

    assert response.status_code == 500
    assert response.text == "Internal Server Error"
    assert diagnostic not in response.text
    docker_client.ping.assert_called_once_with()


def test_operation_audit_records_success_and_failure(api, auth_headers, docker_client, caplog):
    caplog.set_level(logging.INFO, logger=main.logger.name)
    container = MagicMock(short_id="success1", name="success", status="running")
    docker_client.containers.get.return_value = container
    success = api.post("/api/containers/success1/start", headers=auth_headers)
    assert success.status_code == 200

    failed_container = MagicMock()
    failed_container.restart.side_effect = DockerException("restart failed")
    docker_client.containers.get.return_value = failed_container
    failure = api.post("/api/containers/failure1/restart", headers=auth_headers)

    assert failure.status_code == 502
    assert "operation=start outcome=success resource_id=success1" in caplog.text
    assert "operation=restart outcome=failure resource_id=failure1" in caplog.text
