"""Kill the Docker API: accounts, saved progress, leaderboard (PostgreSQL)."""
import hashlib, json, os, secrets, time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, ForeignKey, String, create_engine, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
SessionLocal = sessionmaker(engine)

class Base(DeclarativeBase): pass
class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    salt: Mapped[str] = mapped_column(String(32))
    password_hash: Mapped[str] = mapped_column(String(64))
class Token(Base):
    __tablename__ = "tokens"
    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
class Progress(Base):
    __tablename__ = "progress"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    data: Mapped[dict] = mapped_column(JSONB, default=dict)
    xp: Mapped[int] = mapped_column(default=0, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

@asynccontextmanager
async def lifespan(app):
    for i in range(15):  # wait for the database
        try: Base.metadata.create_all(engine); break
        except Exception:
            if i == 14: raise
            time.sleep(2)
    yield

app = FastAPI(title="Kill the Docker API", lifespan=lifespan)

def db():
    with SessionLocal() as s: yield s

def hpw(pw: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000).hex()

class Cred(BaseModel):
    username: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_]+$")
    password: str = Field(min_length=6, max_length=128)

def issue(s: Session, uid: int) -> dict:
    t = secrets.token_hex(32); s.add(Token(token=t, user_id=uid)); s.commit()
    return {"token": t}

@app.get("/api/health")
def health(): return {"status": "ok"}

@app.post("/api/auth/register", status_code=201)
def register(c: Cred, s: Session = Depends(db)):
    if s.scalar(select(User).where(User.username == c.username.lower())):
        raise HTTPException(409, "Username already taken")
    salt = secrets.token_hex(16)
    u = User(username=c.username.lower(), salt=salt, password_hash=hpw(c.password, salt))
    s.add(u); s.flush(); s.add(Progress(user_id=u.id, data={}, xp=0)); s.commit()
    return issue(s, u.id)

@app.post("/api/auth/login")
def login(c: Cred, s: Session = Depends(db)):
    u = s.scalar(select(User).where(User.username == c.username.lower()))
    if not u or not secrets.compare_digest(u.password_hash, hpw(c.password, u.salt)):
        raise HTTPException(401, "Wrong username or password")
    return issue(s, u.id)

def current(authorization: str = Header(default=""), s: Session = Depends(db)) -> User:
    t = s.get(Token, authorization.removeprefix("Bearer ").strip())
    if not t or t.created_at < datetime.now(timezone.utc) - timedelta(days=30):
        raise HTTPException(401, "Please log in")
    return s.get(User, t.user_id)

class Prog(BaseModel): data: dict

@app.get("/api/progress")
def get_progress(u: User = Depends(current), s: Session = Depends(db)):
    p = s.get(Progress, u.id); return {"username": u.username, "data": p.data if p else {}}

@app.put("/api/progress")
def put_progress(b: Prog, u: User = Depends(current), s: Session = Depends(db)):
    if len(json.dumps(b.data)) > 200_000: raise HTTPException(413, "Too large")
    p = s.get(Progress, u.id)
    try: xp = max(0, min(int(b.data.get("xp", 0)), 10**6))
    except (TypeError, ValueError): xp = 0
    p.data, p.xp = b.data, xp; s.commit(); return {"saved": True}

@app.get("/api/leaderboard")
def board(s: Session = Depends(db)):
    rows = s.execute(select(User.username, Progress.xp).join(Progress, Progress.user_id == User.id).order_by(Progress.xp.desc()).limit(10))
    return [{"username": r[0], "xp": r[1]} for r in rows]
