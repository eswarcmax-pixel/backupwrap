"""BackupWrap API and static host for the React app."""

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import db, delivery, direct
from .config import APP_URL, STATIC_DIR
from .incidents import evaluate
from .operations import expire
from .protection import evaluate as classify_assets
from .routers import agents, auth, connections, coverage, iam, infra, jobs, org, protection, reporting

HEADERS = {
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                               "frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
}


def housekeeping():
    """Things that must happen even when no agent is calling: offline agents, timeouts, escalations."""
    expire()
    for row in db.all_rows("select id from org"):
        classify_assets(row["id"])
        evaluate(row["id"])
    delivery.run()


async def every_minute():
    while True:
        try:
            await asyncio.to_thread(housekeeping)
        except Exception:
            logging.getLogger("uvicorn.error").exception("housekeeping failed")
        await asyncio.sleep(60)


async def every_few_seconds(collector):
    while True:
        try:
            await asyncio.to_thread(collector.due)
        except Exception:
            logging.getLogger("uvicorn.error").exception("collector failed")
        await asyncio.sleep(3)


@asynccontextmanager
async def lifespan(app):
    db.start()
    collector = direct.Collector()
    tasks = [asyncio.create_task(every_minute()), asyncio.create_task(every_few_seconds(collector))]
    yield
    for task in tasks:
        task.cancel()
    collector.stop()
    db.pool.close()


app = FastAPI(title="BackupWrap", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def protect(request: Request, call_next):
    # Browser requests that change anything must come from our own pages. Agents use a bearer token instead.
    if request.method not in ("GET", "HEAD") and not request.url.path.startswith("/api/agent/"):
        # A service account sends its own secret; a browser cannot be tricked into adding that.
        service = request.headers.get("authorization", "").startswith("Bearer bwsa_")
        if not service and request.headers.get("origin") != APP_URL:
            return JSONResponse({"error": "forbidden"}, 403)
    response = await call_next(request)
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


for module in (auth, org, agents, jobs, infra, protection, reporting, connections, coverage, iam):
    app.include_router(module.router)

static = Path(STATIC_DIR).resolve()


@app.get("/{path:path}")
def spa(path: str):
    if path.startswith("api/"):
        raise HTTPException(404, "not found")
    target = (static / path).resolve()
    if path and target.is_relative_to(static) and target.is_file():
        return FileResponse(target)
    return FileResponse(static / "index.html")
