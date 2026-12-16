import asyncio
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from .. import metrics
from ..config import get_settings
from ..db import SessionLocal, get_db
from ..deps import can_manage, can_view, current_user, require_roles, user_from_token
from ..docker_service import DockerError, DockerService, get_docker
from ..models import Deployment, DeploymentEvent, Template, User
from ..schemas import DeploymentCreate, DeploymentOut, EventOut
from ..store import get_store

log = logging.getLogger("scp.deployments")
router = APIRouter(tags=["deployments"])


# --- helpers ---------------------------------------------------------------------------
def to_out(d: Deployment, user: User) -> DeploymentOut:
    out = DeploymentOut.model_validate(d)
    out.owner_name = d.owner.username
    out.can_manage = can_manage(user, d)
    out.url = f"http://{get_settings().public_host}:{d.host_port}" if d.host_port and d.status == "running" else None
    return out


def get_visible(db: Session, user: User, dep_id: int) -> Deployment:
    d = db.get(Deployment, dep_id)
    if not d or not can_view(user, d):
        raise HTTPException(404, "Deployment not found")  # 404 (not 403) so IDs don't leak
    return d


def get_managed(db: Session, user: User, dep_id: int) -> Deployment:
    d = get_visible(db, user, dep_id)
    if not can_manage(user, d):
        raise HTTPException(403, "You do not have permission to manage this deployment")
    return d


def log_event(db: Session, d: Deployment, user: User | None, action: str, ok: bool, message: str = "", username: str | None = None):
    db.add(DeploymentEvent(
        deployment_id=d.id, deployment_name=d.name, owner_id=d.owner_id, user_id=user.id if user else None,
        username=username or (user.username if user else "system"), action=action,
        status="success" if ok else "failed", message=message[:2000],
    ))
    metrics.ACTIONS.labels(action, "success" if ok else "failed").inc()


def allocate_port(db: Session, docker_svc: DockerService) -> int:
    s = get_settings()
    taken = {p for (p,) in db.query(Deployment.host_port).filter(Deployment.host_port.isnot(None)).all()}
    taken |= docker_svc.used_host_ports()
    for port in range(s.app_port_start, s.app_port_end + 1):
        if port not in taken:
            return port
    raise HTTPException(503, f"No free host ports left in {s.app_port_start}-{s.app_port_end}")


# --- list / create ---------------------------------------------------------------------
@router.get("/deployments", response_model=list[DeploymentOut])
def list_deployments(db: Session = Depends(get_db), user: User = Depends(current_user)):
    q = db.query(Deployment).order_by(Deployment.created_at.desc())
    if user.role == "developer":
        q = q.filter(Deployment.owner_id == user.id)
    return [to_out(d, user) for d in q.all()]


def run_deploy(dep_id: int, username: str, docker_svc: DockerService) -> None:
    """Background job: pull image + start container."""
    with SessionLocal() as db:
        d = db.get(Deployment, dep_id)
        if not d:
            return
        try:
            cid = docker_svc.deploy(
                name=d.name, image=d.image, env=d.env or {}, host_port=d.host_port, container_port=d.container_port,
                memory_mb=d.memory_mb, cpus=d.cpus,
                labels={"scp.deployment_id": str(d.id), "scp.owner": d.owner.username},
            )
            d.container_id, d.status, d.error = cid, "running", None
            log_event(db, d, None, "deploy", True, f"Started {d.image} on port {d.host_port or '-'}", username=username)
        except DockerError as exc:
            d.status, d.error = "failed", str(exc)
            log_event(db, d, None, "deploy", False, str(exc), username=username)
        db.commit()


@router.post("/deployments", response_model=DeploymentOut, status_code=202)
def create_deployment(body: DeploymentCreate, tasks: BackgroundTasks, db: Session = Depends(get_db),
                      user: User = Depends(require_roles("admin", "developer")),
                      docker_svc: DockerService = Depends(get_docker)):
    s = get_settings()
    if db.query(Deployment).filter_by(name=body.name).first():
        raise HTTPException(409, "A deployment with this name already exists")
    if db.query(Deployment).filter_by(owner_id=user.id).count() >= s.max_deployments_per_user and user.role != "admin":
        raise HTTPException(429, f"Deployment limit reached ({s.max_deployments_per_user})")

    tpl = db.query(Template).filter_by(slug=body.template_slug).first() if body.template_slug else None
    if body.template_slug and not tpl:
        raise HTTPException(404, "Template not found")
    image = body.image or (tpl.image if tpl else None)
    if not image:
        raise HTTPException(422, "Provide a template or an image")
    memory = min(body.memory_mb or (tpl.memory_mb if tpl else s.default_memory_mb), s.max_memory_mb)
    cpus = min(body.cpus or (tpl.cpus if tpl else s.default_cpus), s.max_cpus)
    port = body.container_port or (tpl.container_port if tpl else None)
    env = {**(tpl.env if tpl else {}), **body.env}

    d = Deployment(
        name=body.name, owner_id=user.id, template_slug=body.template_slug, image=image,
        status="deploying", container_port=port, host_port=allocate_port(db, docker_svc) if port else None,
        env=env, memory_mb=memory, cpus=cpus,
    )
    db.add(d)
    db.commit()
    db.refresh(d)
    tasks.add_task(run_deploy, d.id, user.username, docker_svc)
    return to_out(d, user)


# --- single deployment -----------------------------------------------------------------
@router.get("/deployments/{dep_id}", response_model=DeploymentOut)
def get_deployment(dep_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return to_out(get_visible(db, user, dep_id), user)


def lifecycle(action: str):
    def endpoint(dep_id: int, db: Session = Depends(get_db), user: User = Depends(current_user),
                 docker_svc: DockerService = Depends(get_docker)):
        d = get_managed(db, user, dep_id)
        if not d.container_id:
            raise HTTPException(409, "Deployment has no container yet")
        try:
            getattr(docker_svc, action)(d.container_id)
            d.status = "stopped" if action == "stop" else "running"
            d.error = None
            log_event(db, d, user, action, True)
        except DockerError as exc:
            d.error = str(exc)
            log_event(db, d, user, action, False, str(exc))
            db.commit()
            raise HTTPException(502, str(exc))
        db.commit()
        return to_out(d, user)
    return endpoint


for _a in ("start", "stop", "restart"):
    router.add_api_route(f"/deployments/{{dep_id}}/{_a}", lifecycle(_a), methods=["POST"], response_model=DeploymentOut)


@router.delete("/deployments/{dep_id}", status_code=204)
def delete_deployment(dep_id: int, db: Session = Depends(get_db), user: User = Depends(current_user),
                      docker_svc: DockerService = Depends(get_docker)):
    d = get_managed(db, user, dep_id)
    try:
        if d.container_id:
            docker_svc.remove(d.container_id)
    except DockerError as exc:
        raise HTTPException(502, str(exc))
    log_event(db, d, user, "delete", True, f"Removed {d.image}")
    metrics.forget(d.name, d.owner.username)
    get_store().clear(d.id)
    db.delete(d)
    db.commit()


# --- logs / stats / history ------------------------------------------------------------
@router.get("/deployments/{dep_id}/logs")
def get_logs(dep_id: int, tail: int = Query(200, ge=1, le=2000), db: Session = Depends(get_db),
             user: User = Depends(current_user), docker_svc: DockerService = Depends(get_docker)):
    d = get_visible(db, user, dep_id)
    if not d.container_id:
        return {"logs": d.error or ""}
    try:
        return {"logs": docker_svc.logs(d.container_id, tail)}
    except DockerError as exc:
        raise HTTPException(502, str(exc))


@router.get("/deployments/{dep_id}/stats")
def get_stats(dep_id: int, points: int = Query(60, ge=1, le=120), db: Session = Depends(get_db),
              user: User = Depends(current_user)):
    d = get_visible(db, user, dep_id)
    history = get_store().samples(d.id, points)
    return {"status": d.status, "memory_limit": d.memory_mb * 1024 * 1024, "cpu_limit": d.cpus,
            "current": history[-1] if history else None, "history": history}


@router.get("/deployments/{dep_id}/history", response_model=list[EventOut])
def deployment_history(dep_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    d = get_visible(db, user, dep_id)
    return db.query(DeploymentEvent).filter_by(deployment_id=d.id).order_by(DeploymentEvent.id.desc()).limit(200).all()


@router.get("/history", response_model=list[EventOut])
def global_history(limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db), user: User = Depends(current_user)):
    q = db.query(DeploymentEvent).order_by(DeploymentEvent.id.desc())
    if user.role == "developer":
        q = q.filter(DeploymentEvent.owner_id == user.id)
    return q.limit(limit).all()


@router.get("/overview")
def overview(db: Session = Depends(get_db), user: User = Depends(current_user)):
    deps = [d for d in db.query(Deployment).all() if can_view(user, d)]
    store, cpu, mem = get_store(), 0.0, 0
    for d in deps:
        if d.status == "running":
            s = store.samples(d.id, 1)
            if s:
                cpu += s[-1]["cpu_percent"]; mem += s[-1]["memory_bytes"]
    by = {k: sum(1 for d in deps if d.status == k) for k in ("running", "stopped", "failed", "deploying")}
    return {"total": len(deps), **by, "cpu_percent": round(cpu, 2), "memory_bytes": mem,
            "docker_ok": get_docker().ping()}


# --- live logs over WebSocket ----------------------------------------------------------
@router.websocket("/ws/deployments/{dep_id}/logs")
async def ws_logs(ws: WebSocket, dep_id: int, token: str = Query(""), tail: int = Query(100, ge=0, le=1000)):
    with SessionLocal() as db:
        user = user_from_token(token, db)
        d = db.get(Deployment, dep_id) if user else None
        cid = d.container_id if d and can_view(user, d) else None
    if not cid:
        await ws.close(code=4403)
        return
    await ws.accept()
    loop, queue = asyncio.get_running_loop(), asyncio.Queue(maxsize=2000)
    docker_svc = get_docker()
    try:
        stream = docker_svc.stream_logs(cid, tail)
    except DockerError as exc:
        await ws.send_text(f"[error] {exc}")
        await ws.close()
        return

    def pump():
        try:
            for chunk in stream:
                loop.call_soon_threadsafe(queue.put_nowait, chunk.decode("utf-8", "replace").rstrip("\n"))
        except Exception:  # noqa: BLE001 - stream closed
            pass
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, None)

    loop.run_in_executor(None, pump)

    async def watch_client():
        try:
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            pass

    watcher = asyncio.create_task(watch_client())
    try:
        while not watcher.done():
            try:
                line = await asyncio.wait_for(queue.get(), timeout=1.0)
            except asyncio.TimeoutError:
                continue
            if line is None:
                break
            await ws.send_text(line)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        watcher.cancel()
        try:
            stream.close()
        except Exception:  # noqa: BLE001
            pass
