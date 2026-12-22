import os
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("DASHBOARD_API_KEY", "test-dashboard-key-with-32-chars")

from app import main


@pytest.fixture
def docker_client(monkeypatch):
    client = MagicMock()
    client.ping.return_value = True
    client.containers.list.return_value = []
    client.images.list.return_value = []
    monkeypatch.setattr(main, "d", client)
    return client


@pytest.fixture
def api(docker_client):
    return TestClient(main.app)


@pytest.fixture
def auth_headers():
    return {"Authorization": f"Bearer {main.KEY}"}
