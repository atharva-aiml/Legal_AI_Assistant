import logging
import re
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.infrastructure.config import (
    EXPOSE_API_DOCS,
    EXPOSE_INTERNAL_AI_ROUTES,
    FRONTEND_ORIGIN,
    MAX_JSON_BODY_BYTES,
    MAX_UPLOAD_BYTES,
)
from app.web.api import container
from app.web.api.auth_routes import router as auth_router
from app.web.api.chat_search_routes import router as chat_search_router
from app.web.api.client_matter_routes import router as client_matter_router
from app.web.api.common import BadRequestParam, UnsupportedMediaType, client_ip, framework_error, too_many_requests
from app.web.api.deadline_notification_routes import router as deadline_notification_router
from app.web.api.document_routes import router as document_router
from app.web.chat_router import router as chat_router
from app.web.ingest_router import router as ingest_router

# The whole backend in one process (formerly Java for auth/CRUD + Python for
# AI): the public /api/* surface the frontend calls, plus Document Ingestion
# (SD-004) and AI Chat (SD-005), which /api reaches in-process
# (app/infrastructure/ai_bridges.py) instead of over HTTP.

logging.basicConfig(level=logging.INFO)

ALLOWED_METHODS = ["GET", "POST", "PATCH", "DELETE", "OPTIONS"]


@asynccontextmanager
async def lifespan(_: FastAPI):
    container.notification_scheduler.start()  # SD-006: hourly Deadline reminder scan
    yield
    container.notification_scheduler.stop()


# /docs, /redoc and /openapi.json publish a map of every route — off unless
# EXPOSE_API_DOCS=true (local debugging only).
app = FastAPI(
    title="Legal AI Assistant - Backend",
    lifespan=lifespan,
    docs_url="/docs" if EXPOSE_API_DOCS else None,
    redoc_url="/redoc" if EXPOSE_API_DOCS else None,
    openapi_url="/openapi.json" if EXPOSE_API_DOCS else None,
)

app.include_router(auth_router)
app.include_router(client_matter_router)
app.include_router(deadline_notification_router)
app.include_router(document_router)
app.include_router(chat_search_router)

if EXPOSE_INTERNAL_AI_ROUTES:
    # Unauthenticated by design (they trusted their only caller, the old Java
    # backend) — debugging aid only, off unless explicitly enabled.
    app.include_router(ingest_router)
    app.include_router(chat_router)


# ---------------------------------------------------------------- CORS
# The browser calls /api cross-origin (frontend :3000 -> backend), so CORS is
# enforced; credentials must be allowed for the session cookie (System
# Architecture §5). Like the Spring config this replaces, a cross-origin
# /api request from any other origin is refused outright (403) rather than
# merely left without CORS headers.

app.add_middleware(
    CORSMiddleware,
    allow_origins=[FRONTEND_ORIGIN],
    allow_methods=ALLOWED_METHODS,
    allow_headers=["*"],
    allow_credentials=True,
)


# Every backend response is JSON or a file download — never a page to render
# or frame — so the headers lock all of that down outright.
SECURITY_HEADERS = {
    "x-content-type-options": "nosniff",  # a download is never sniffed into HTML/script
    "x-frame-options": "DENY",
    "content-security-policy": "default-src 'none'; frame-ancestors 'none'; sandbox",
    "referrer-policy": "no-referrer",
    "cross-origin-resource-policy": "same-site",
}


@app.middleware("http")
async def reject_foreign_origins(request: Request, call_next):
    origin = request.headers.get("origin")
    if origin and request.url.path.startswith("/api/") and origin != FRONTEND_ORIGIN:
        own = urlsplit(str(request.base_url))
        if origin.rstrip("/") != f"{own.scheme}://{own.netloc}":
            return PlainTextResponse("Invalid CORS request", status_code=403)
    if request.url.path.startswith("/api/"):
        retry_after = container.rate_limits.check((container.rate_limits.api_per_ip, client_ip(request)))
        if retry_after is not None:
            response = too_many_requests(retry_after)
        else:
            response = await call_next(request)
    else:
        response = await call_next(request)
    # In production /api is reached through Vercel's rewrite proxy (frontend
    # origin -> Cloud Run). Per-lawyer responses must never be stored by a
    # shared CDN cache, or one Firm could be served another's data (BR-008).
    if request.url.path.startswith("/api/") and "cache-control" not in response.headers:
        response.headers["cache-control"] = "private, no-store"
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    if request.url.scheme == "https":
        response.headers.setdefault("strict-transport-security", "max-age=31536000; includeSubDomains")
    return response


# ---------------------------------------------------------------- body size
# A request body is capped before it's buffered: uploads at MAX_UPLOAD_BYTES
# (plus multipart framing), everything else (JSON) at MAX_JSON_BODY_BYTES.
# Checked against Content-Length up front, and counted as it streams for a
# body sent without one.

_UPLOAD_PATH = re.compile(r"^/api/matters/[^/]+/documents$")
_MULTIPART_OVERHEAD = 64 * 1024


class BodySizeLimit:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        is_upload = scope["method"] == "POST" and _UPLOAD_PATH.match(scope["path"])
        limit = MAX_UPLOAD_BYTES + _MULTIPART_OVERHEAD if is_upload else MAX_JSON_BODY_BYTES

        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None:
            try:
                too_big = int(declared) > limit
            except ValueError:
                too_big = False  # malformed: the server itself rejects it
            if too_big:
                return await framework_error(413, scope["path"])(scope, receive, send)

        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    # FastAPI re-raises an HTTPException from body parsing as-is,
                    # so this reaches on_http_exception -> a Spring-shaped 413.
                    raise HTTPException(status_code=413)
            return message

        await self.app(scope, limited_receive, send)


app.add_middleware(BodySizeLimit)


# ---------------------------------------------------------------- errors
# /api keeps the Spring-shaped bodies the frontend was built against; the
# internal AI routes keep FastAPI's defaults, exactly as before.


def _is_api(request: Request) -> bool:
    return request.url.path.startswith("/api")


@app.exception_handler(RequestValidationError)
async def on_validation_error(request: Request, exc: RequestValidationError):
    if _is_api(request):
        return framework_error(400, request.url.path)
    return await request_validation_exception_handler(request, exc)


@app.exception_handler(BadRequestParam)
async def on_bad_request_param(request: Request, _: BadRequestParam):
    return framework_error(400, request.url.path)


@app.exception_handler(UnsupportedMediaType)
async def on_unsupported_media_type(request: Request, _: UnsupportedMediaType):
    return framework_error(415, request.url.path)


@app.exception_handler(StarletteHTTPException)
async def on_http_exception(request: Request, exc: StarletteHTTPException):
    if _is_api(request):
        return framework_error(exc.status_code, request.url.path)
    return await http_exception_handler(request, exc)


@app.exception_handler(Exception)
async def on_unhandled(request: Request, exc: Exception):
    logging.getLogger("app").error("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return framework_error(500, request.url.path)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
