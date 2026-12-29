import asyncio
import json
import logging
import os
import time
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text
from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from backend import monitoring
from backend.db import DB
from backend.routes import auth, bills, products, reports, staff, subscriptions
from backend.security import COOKIE, SECURE
from backend.services.reservations import sweep


async def recovery() -> None:
    while True:
        try:
            await run_in_threadpool(sweep)
        except SQLAlchemyError:
            logging.warning("Payment status sweep unavailable")
        await asyncio.sleep(30)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    task = asyncio.create_task(recovery()) if os.environ["APP_ENV"] != "test" else None
    try:
        yield
    finally:
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


app = FastAPI(
    lifespan=lifespan,
    title="PantryPal",
    docs_url=None if SECURE else "/docs",
    redoc_url=None,
    openapi_url=None if SECURE else "/openapi.json",
)
origins = [
    s.strip()
    for s in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if s.strip()
]


def validate_origins(values: list[str], public_url: str, secure: bool) -> None:
    if not values or (secure and public_url not in values):
        raise RuntimeError("APP_BASE_URL must be an explicitly trusted HTTPS origin")
    for value in values:
        parsed = urlsplit(value)
        if (
            not parsed.hostname
            or parsed.username is not None
            or "*" in value
            or parsed.scheme not in ({"https"} if secure else {"https", "http"})
            or value != f"{parsed.scheme}://{parsed.netloc}"
            or any(c.isspace() for c in value)
            or parsed.port == 0
        ):
            raise RuntimeError("Invalid browser origin")


validate_origins(origins, os.getenv("APP_BASE_URL", ""), SECURE)
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
    allow_headers=["Content-Type", "Authorization"],
)
logger = logging.getLogger("uvicorn.error")
monitoring.configure()
attempts: Counter[tuple[str, str]] = Counter()
window = 0


@app.middleware("http")
async def protect(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    global window
    started = time.monotonic()
    trace = uuid4().hex
    path = request.url.path
    if request.method not in {"GET", "OPTIONS", "HEAD"}:
        if (
            (SECURE and COOKIE in request.cookies and "origin" not in request.headers)
            or request.headers.get("origin") not in [None, *origins]
            or request.headers.get("sec-fetch-site") == "cross-site"
            and "origin" not in request.headers
        ):
            return JSONResponse({"error": "Untrusted origin"}, 403)
        length = request.headers.get("content-length", "0")
        if (
            not length.isdigit()
            or int(length) > 1048576
            or "transfer-encoding" in request.headers
        ):
            return JSONResponse({"error": "Request too large"}, 413)
        if (
            path.startswith(
                (
                    "/api/auth/",
                    "/api/payments/",
                    "/api/invite/",
                    "/api/org/invite",
                    "/api/subscription/developer-mode",
                )
            )
            and path != "/api/payments/webhook"
        ):
            if int(started // 900) != window:
                attempts.clear()
                window = int(started // 900)
            key = (request.client.host if request.client else "", path.split("/")[2])
            attempts[key] += 1
            if attempts[key] > 60:
                return JSONResponse({"error": "Too many requests"}, 429)
    try:
        response = await call_next(request)
    except Exception as exc:
        monitoring.report_failure(exc)
        logger.error(json.dumps(dict(request_id=trace, error=type(exc).__name__)))
        response = JSONResponse({"error": "Internal server error"}, 500)
    response.headers["X-Request-ID"] = trace
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    if SECURE:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    route = getattr(request.scope.get("route"), "path", "unmatched")
    labels = (request.method, route, str(response.status_code))
    monitoring.requests.labels(*labels).inc()
    monitoring.duration.labels(*labels).observe(time.monotonic() - started)
    logger.info(
        json.dumps(
            dict(
                request_id=trace,
                method=request.method,
                status=response.status_code,
                duration_ms=round((time.monotonic() - started) * 1000),
            )
        )
    )
    return response


@app.exception_handler(HTTPException)
async def error(request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(
        {"error": exc.detail, "message": exc.detail}, exc.status_code, headers=exc.headers
    )


@app.exception_handler(RequestValidationError)
async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        {"error": "Invalid request", "fields": [list(e["loc"]) for e in exc.errors()]}, 400
    )


@app.exception_handler(SQLAlchemyError)
async def unavailable(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    if isinstance(exc, IntegrityError):
        return JSONResponse({"error": "Duplicate or conflicting data"}, 409)
    if isinstance(exc, DataError):
        return JSONResponse({"error": "Invalid data"}, 400)
    monitoring.report_failure(exc)
    logger.error(json.dumps(dict(database_error=type(exc).__name__)))
    return JSONResponse({"error": "Database unavailable"}, 503)


@app.get("/health/live")
def live() -> dict:
    return {"status": "ok"}


@app.get("/health/ready")
def ready(db: DB) -> dict:
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.get("/metrics")
def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


for module in (auth, staff, products, bills, subscriptions, reports):
    app.include_router(module.router)

public = Path("dist/public").resolve()
if (public / "index.html").is_file():

    @app.get("/{path:path}", include_in_schema=False)
    def react(path: str) -> FileResponse:
        file = (public / path).resolve()
        if path.startswith("api/") or not file.is_relative_to(public):
            raise HTTPException(404, "Not found")
        return FileResponse(file if file.is_file() else public / "index.html")
