"""FastAPI application entry point."""
from __future__ import annotations

import logging
import secrets
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .api import auth, devices, servers, subscription, system, users
from .config import settings
from .database import SessionLocal, init_db
from .models import Admin, ServerNode
from .security import hash_password
from .services.audit import audit
from .services.sync import sync_active_peers
from .wireguard.manager import WireGuardError, wg_manager

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
log = logging.getLogger("app")


# ------------------------------------------------------------- bootstrap
def bootstrap() -> None:
    """Create the first admin and a default server node on empty DB."""
    settings.ensure_dirs()
    init_db()
    db = SessionLocal()
    try:
        if db.query(Admin).count() == 0:
            password = settings.ADMIN_PASSWORD or secrets.token_urlsafe(12)
            admin = Admin(
                username=settings.ADMIN_USERNAME,
                password_hash=hash_password(password),
            )
            db.add(admin)
            db.commit()
            if settings.ADMIN_PASSWORD:
                log.info("bootstrap admin created: %s (password from ADMIN_PASSWORD)",
                         settings.ADMIN_USERNAME)
            else:
                log.warning(
                    "BOOTSTRAP ADMIN CREATED — username: %s  password: %s "
                    "(store it now, it is printed only once)",
                    settings.ADMIN_USERNAME, password,
                )
        if db.query(ServerNode).count() == 0:
            host = settings.PUBLIC_ENDPOINT or "127.0.0.1"
            db.add(ServerNode(
                name="Primary server",
                host=host,
                port=settings.WG_PORT,
                country=None, city=None, is_primary=True,
            ))
            db.commit()
        audit("app_started", actor="system")
    finally:
        db.close()


def _bring_up_vpn() -> None:
    """Create/configure the WireGuard interface and push active peers."""
    try:
        wg_manager.ensure_interface()
        result = sync_active_peers()
        log.info("wireguard ready: %s", result)
    except WireGuardError as exc:
        log.warning("wireguard not initialised (will retry on demand): %s", exc)
    except Exception as exc:  # noqa: BLE001
        log.exception("unexpected error bringing up wireguard: %s", exc)


# ------------------------------------------------------------- lifecycle
@asynccontextmanager
async def lifespan(app: FastAPI):
    bootstrap()
    t = threading.Thread(target=_bring_up_vpn, name="wg-bringup", daemon=True)
    t.start()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/api/docs" if settings.ENV != "production" else None,
    redoc_url=None,
)

if settings.CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    if settings.ALLOW_EMBED:
        # preview/iframe mode: frame-ancestors replaces X-Frame-Options
        # (X-Frame-Options is simply never set in this branch)
        response.headers.setdefault(
            "Content-Security-Policy", "frame-ancestors *"
        )
    else:
        response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault(
        "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
    )
    return response


# --------------------------------------------------------------- routers
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(devices.router)
app.include_router(servers.router)
app.include_router(system.router)
app.include_router(subscription.router)  # public Happ subscription (token-gated)


@app.get("/api/ping")
def ping():
    return {"pong": True}


# ------------------------------------------- static frontend (SPA fallback)
if settings.FRONTEND_DIST.exists():
    assets_dir = settings.FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def spa(full_path: str):
        # API paths must 404 rather than fall through to index.html
        if full_path.startswith("api/"):
            return JSONResponse({"detail": "not found"}, status_code=404)
        candidate = settings.FRONTEND_DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(settings.FRONTEND_DIST / "index.html")
