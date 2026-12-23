"""FastAPI dependencies: auth, rate limiting, audit actor."""
from __future__ import annotations

from fastapi import Depends, Header, HTTPException, Request, status
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from .config import settings
from .database import get_db
from .models import Admin
from .ratelimit import LoginRateLimiter, RateLimiter
from .security import decode_access_token

api_limiter = RateLimiter(settings.API_RATE_LIMIT, 60.0)
login_limiter = LoginRateLimiter(settings.LOGIN_RATE_LIMIT)


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def enforce_api_rate_limit(request: Request) -> None:
    if settings.ENV == "test":
        return
    ip = client_ip(request)
    if not api_limiter.check(f"api:{ip}"):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="rate limit exceeded",
            headers={"Retry-After": str(api_limiter.retry_after(f"api:{ip}"))},
        )


def get_current_admin(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> Admin:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token")
    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = decode_access_token(token)
    except InvalidTokenError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid or expired token")
    admin = db.get(Admin, int(payload["sub"]))
    if not admin or not admin.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "account disabled")
    if admin.token_version != payload.get("tv"):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "token revoked")
    return admin
