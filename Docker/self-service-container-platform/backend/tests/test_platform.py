def deploy(client, headers, name="web-1", **extra):
    r = client.post("/deployments", json={"name": name, "template_slug": "nginx", **extra}, headers=headers)
    assert r.status_code == 202, r.text
    return r.json()


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_auth_flow(client):
    assert client.get("/deployments").status_code == 401
    bad = client.post("/auth/login", json={"username": "admin", "password": "wrong-password"})
    assert bad.status_code == 401
    assert client.post("/auth/register", json={"username": "x", "password": "short"}).status_code == 422
    r = client.post("/auth/register", json={"username": "carol", "password": "password123"})
    assert r.status_code == 201 and r.json()["role"] == "developer"
    assert client.post("/auth/register", json={"username": "CAROL", "password": "password123"}).status_code == 409


def test_login_rate_limit(client):
    codes = [client.post("/auth/login", json={"username": "ratelimited", "password": "wrong-password"}).status_code for _ in range(12)]
    assert codes[0] == 401 and codes[-1] == 429


def test_templates_seeded_and_admin_only_write(client, admin, dev):
    items = client.get("/templates", headers=dev).json()
    assert {"nginx", "redis", "postgres"} <= {t["slug"] for t in items}
    body = {"slug": "custom", "name": "Custom", "image": "busybox"}
    assert client.post("/templates", json=body, headers=dev).status_code == 403
    assert client.post("/templates", json=body, headers=admin).status_code == 201
    assert client.delete("/templates/custom", headers=admin).status_code == 204


def test_deploy_lifecycle_and_history(client, dev, fake):
    d = deploy(client, dev, "life-1")
    assert 20000 <= d["host_port"] <= 20100 and d["owner_name"] == "alice"
    got = client.get(f"/deployments/{d['id']}", headers=dev).json()
    assert got["status"] == "running" and got["url"].endswith(str(d["host_port"]))

    assert client.post(f"/deployments/{d['id']}/stop", headers=dev).json()["status"] == "stopped"
    assert client.post(f"/deployments/{d['id']}/start", headers=dev).json()["status"] == "running"
    assert client.post(f"/deployments/{d['id']}/restart", headers=dev).json()["status"] == "running"

    actions = [e["action"] for e in client.get(f"/deployments/{d['id']}/history", headers=dev).json()]
    assert actions[::-1] == ["deploy", "stop", "start", "restart"]

    assert "hello" in client.get(f"/deployments/{d['id']}/logs", headers=dev).json()["logs"]

    assert client.delete(f"/deployments/{d['id']}", headers=dev).status_code == 204
    assert client.get(f"/deployments/{d['id']}", headers=dev).status_code == 404
    # history survives deletion
    assert any(e["deployment_name"] == "life-1" and e["action"] == "delete" for e in client.get("/history", headers=dev).json())


def test_ports_are_unique_and_skip_busy_ports(client, dev, fake):
    fake.ports = {20000, 20001}
    a, b = deploy(client, dev, "port-a"), deploy(client, dev, "port-b")
    assert a["host_port"] == 20002 and b["host_port"] == 20003
    fake.ports = set()


def test_failed_deploy_is_recorded(client, dev, fake):
    fake.fail_images.add("ghost:latest")
    d = client.post("/deployments", json={"name": "bad-one", "image": "ghost:latest", "container_port": 80}, headers=dev).json()
    got = client.get(f"/deployments/{d['id']}", headers=dev).json()
    assert got["status"] == "failed" and "pull access denied" in got["error"]
    ev = client.get(f"/deployments/{d['id']}/history", headers=dev).json()
    assert ev[0]["status"] == "failed"


def test_validation_and_duplicates(client, dev):
    assert client.post("/deployments", json={"name": "Bad Name!", "template_slug": "nginx"}, headers=dev).status_code == 422
    assert client.post("/deployments", json={"name": "no-image"}, headers=dev).status_code == 422
    assert client.post("/deployments", json={"name": "dup-1", "template_slug": "nope"}, headers=dev).status_code == 404
    deploy(client, dev, "dup-ok")
    assert client.post("/deployments", json={"name": "dup-ok", "template_slug": "nginx"}, headers=dev).status_code == 409


def test_resource_caps(client, dev):
    d = deploy(client, dev, "capped", memory_mb=999999, cpus=64)
    assert d["memory_mb"] == 2048 and d["cpus"] == 2.0


def test_rbac_isolation(client, admin, dev, dev2, viewer):
    d = deploy(client, dev, "private-1")
    # other developer: cannot see or touch it
    assert client.get(f"/deployments/{d['id']}", headers=dev2).status_code == 404
    assert client.post(f"/deployments/{d['id']}/stop", headers=dev2).status_code == 404
    assert d["name"] not in [x["name"] for x in client.get("/deployments", headers=dev2).json()]
    # viewer: can read everything, cannot change anything or deploy
    assert d["name"] in [x["name"] for x in client.get("/deployments", headers=viewer).json()]
    assert client.get(f"/deployments/{d['id']}/logs", headers=viewer).status_code == 200
    assert client.post(f"/deployments/{d['id']}/stop", headers=viewer).status_code == 403
    assert client.delete(f"/deployments/{d['id']}", headers=viewer).status_code == 403
    assert client.post("/deployments", json={"name": "v-try", "template_slug": "nginx"}, headers=viewer).status_code == 403
    assert client.get(f"/deployments/{d['id']}", headers=viewer).json()["can_manage"] is False
    # admin: sees and manages all
    assert client.post(f"/deployments/{d['id']}/stop", headers=admin).status_code == 200
    # user admin endpoints
    assert client.get("/users", headers=dev).status_code == 403
    assert client.get("/users", headers=admin).status_code == 200


def test_admin_cannot_lock_self_out(client, admin):
    me = client.get("/auth/me", headers=admin).json()
    assert client.patch(f"/users/{me['id']}", json={"role": "viewer"}, headers=admin).status_code == 400


def test_stats_and_overview(client, dev):
    from app.sampler import sample_once
    d = deploy(client, dev, "stats-1")
    sample_once(); sample_once()
    st = client.get(f"/deployments/{d['id']}/stats", headers=dev).json()
    assert len(st["history"]) == 2 and st["current"]["cpu_percent"] == 3.5
    ov = client.get("/overview", headers=dev).json()
    assert ov["running"] >= 1 and ov["memory_bytes"] > 0
    assert "scp_deployment_cpu_percent" in client.get("/metrics").text


def test_websocket_logs(client, admin, dev, dev2):
    d = deploy(client, dev, "ws-1")
    token = dev["Authorization"].split()[1]
    with client.websocket_connect(f"/ws/deployments/{d['id']}/logs?token={token}") as ws:
        assert ws.receive_text() == "line one"
        assert ws.receive_text() == "line two"
    import pytest
    from starlette.websockets import WebSocketDisconnect
    bad = dev2["Authorization"].split()[1]
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/ws/deployments/{d['id']}/logs?token={bad}"):
            pass
