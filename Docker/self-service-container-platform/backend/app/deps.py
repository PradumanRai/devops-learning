from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .db import get_db
from .models import Deployment, User
from .security import decode_token

bearer = HTTPBearer(auto_error=False)


def user_from_token(token: str | None, db: Session) -> User | None:
    payload = decode_token(token) if token else None
    if not payload:
        return None
    user = db.get(User, int(payload["sub"]))
    return user if user and user.is_active else None


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    user = user_from_token(creds.credentials if creds else None, db)
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    return user


def require_roles(*roles: str):
    def checker(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires role: {' or '.join(roles)}")
        return user
    return checker


# --- RBAC policy -------------------------------------------------------------------
# admin     : everything
# developer : create deployments; view + manage only their own
# viewer    : read-only access to all deployments, metrics, logs and history
def can_view(user: User, dep: Deployment) -> bool:
    return user.role in ("admin", "viewer") or dep.owner_id == user.id


def can_manage(user: User, dep: Deployment) -> bool:
    return user.role == "admin" or (user.role == "developer" and dep.owner_id == user.id)
