"""BackupWrap API and static host for the React app."""

from contextlib import asynccontextmanager
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import db, security_log, vault
from .config import APP_URL, STATIC_DIR, SECURE_COOKIES
from .iam.routes import PUBLIC_PREFIXES
from .routers import agents, auth, automation, cyber, connections, coverage, iam, infra, jobs, onboarding, org, plans, protection, reporting
from .routers import dr, files, public, sso, system

HEADERS = {
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                               "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), geolocation=(), microphone=(), payment=(), usb=()",
}
if SECURE_COOKIES:  # served over HTTPS: tell browsers never to use anything else
    HEADERS["Strict-Transport-Security"] = "max-age=31536000"


@asynccontextmanager
async def lifespan(app):
    db.start()  # the schema is made by app.setup; scheduled work runs in app.worker
    if vault.enabled():
        changed, unreadable = vault.reseal()  # encrypts secrets left in the clear by earlier versions
        if changed or unreadable:
            logging.getLogger("uvicorn.error").warning("secrets sealed: %s, unreadable: %s", changed, unreadable)
    yield
    db.pool.close()


app = FastAPI(title="BackupWrap", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def protect(request: Request, call_next):
    # Browser requests that change anything must come from our own pages. Agents use a bearer token instead.
    if request.method not in ("GET", "HEAD") and not request.url.path.startswith("/api/agent/"):
        # A service account sends its own secret; a browser cannot be tricked into adding that.
        service = request.headers.get("authorization", "").startswith("Bearer bwsa_")
        if not service and request.headers.get("origin") != APP_URL:
            security_log.event("cross_origin_refused", path=request.url.path, origin=request.headers.get("origin"))
            return JSONResponse({"error": "forbidden"}, 403)
    # Before anyone is signed in there is no organization yet: finding it is work that spans them.
    path = request.url.path
    public = path.startswith(PUBLIC_PREFIXES) or (request.method, path) == ("POST", "/api/org") \
        or (request.method == "POST" and path.startswith("/api/team/invitations/") and path.endswith("/accept"))
    token = db.spanning.set(public)
    try:
        response = await call_next(request)
    finally:
        db.spanning.reset(token)
    response.headers.update(HEADERS)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(StarletteHTTPException)
async def http_error(request, exc):
    return JSONResponse({"error": exc.detail}, exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    first = exc.errors()[0]
    return JSONResponse({"error": f"{first['loc'][-1]}: {first['msg']}"}, 422)


@app.get("/api/health")
def health():
    db.one("select 1")
    return {"ok": True}


for module in (auth, org, agents, jobs, infra, protection, reporting, connections, coverage, iam, onboarding, plans, cyber, automation, dr, system, public, sso, files):
    app.include_router(module.router)

static = Path(STATIC_DIR).resolve()


@app.get("/{path:path}")
def spa(path: str):
    if path.startswith("api/"):
        raise HTTPException(404, "not found")
    target = (static / path).resolve()
    if path and target.is_relative_to(static) and target.is_file():
        return FileResponse(target)
    if path.startswith("assets/"):  # a file of an earlier version: say so, rather than answer with the page
        raise HTTPException(404, "not found")
    return FileResponse(static / "index.html")
