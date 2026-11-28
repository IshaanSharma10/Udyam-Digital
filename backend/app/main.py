import json
import logging
import os
import time
import uuid
from collections import defaultdict, deque

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("DATA_DIR", os.path.join(BACKEND_DIR, "data"))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(BACKEND_DIR, ".env"))

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import advisor, consent, full_story, kyc, orders, public, quote, staff
from app.services.masking import mask_payload
from app.store import init_db

app = FastAPI(title="Udyam Digital API")

error_logger = logging.getLogger("udyam.errors")
if not error_logger.handlers:
    handler = logging.FileHandler(os.path.join(BACKEND_DIR, "app", "errors.log"), encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    error_logger.addHandler(handler)
    error_logger.setLevel(logging.ERROR)

# ALLOWED_ORIGINS is a comma-separated list (e.g. "https://udyam-digital.vercel.app") - set it in
# production to the real deployed frontend URL. localhost:5173 (the Vite dev server) is always
# included so local development keeps working regardless of what's configured.
_extra_origins = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", *_extra_origins],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup():
    init_db()
    try:
        # Self-healing fix for a recurring bug: the K01-K12 KYC specimens' address_proof.png
        # files have a fixed bill date baked in, while core.engine.TODAY tracks the real calendar
        # date - every day that passes brings them closer to core.kyc's 90-day staleness reject,
        # which has now silently broken the demo specimens twice. Rewriting is cheap (a no-op once
        # already fresh) and runs on every boot so this can never recur again without someone
        # noticing - see scripts/refresh_specimen_address_proofs.py for the full story.
        from scripts.refresh_specimen_address_proofs import ensure_specimens_fresh
        ensure_specimens_fresh()
    except Exception:
        # Never let a demo-data refresh failure take down the whole API - this only affects the
        # specimen picker, not a real customer's own uploaded documents.
        error_logger.exception("specimen auto-refresh failed on startup")


@app.exception_handler(Exception)
def unhandled_exception_handler(request: Request, exc: Exception):
    # The real exception (which can contain internal file paths, query details, etc.) is logged
    # server-side only - the client gets a generic message plus an id to quote when reporting it,
    # never the exception text itself.
    error_id = uuid.uuid4().hex[:8]
    error_logger.error("error_id=%s %s %s -> %r", error_id, request.method, request.url.path, exc)
    return JSONResponse(status_code=400, content={"detail": "Something went wrong on our side.", "error_id": error_id})


# Simple per-IP sliding-window rate limit - defends against naive hammering of the API. Exempts
# Starlette's TestClient (host "testclient") so the backend test suite, which fires far more than
# RATE_LIMIT_MAX requests per minute, is never affected by it.
RATE_LIMIT_WINDOW_SECONDS = 60
RATE_LIMIT_MAX_REQUESTS = 300
_request_log: dict[str, deque] = defaultdict(deque)


@app.middleware("http")
async def rate_limit(request: Request, call_next):
    client_host = request.client.host if request.client else "unknown"
    if client_host != "testclient":
        now = time.monotonic()
        hits = _request_log[client_host]
        while hits and now - hits[0] > RATE_LIMIT_WINDOW_SECONDS:
            hits.popleft()
        if len(hits) >= RATE_LIMIT_MAX_REQUESTS:
            return JSONResponse(status_code=429, content={"detail": "Too many requests - please slow down."})
        hits.append(now)
    return await call_next(request)


@app.middleware("http")
async def mask_responses(request: Request, call_next):
    response = await call_next(request)
    content_type = response.headers.get("content-type", "")
    if "application/json" not in content_type:
        return response
    body = b"".join([chunk async for chunk in response.body_iterator])
    try:
        data = json.loads(body)
    except ValueError:
        return response
    masked = mask_payload(data)
    headers = {k: v for k, v in response.headers.items() if k.lower() not in ("content-length", "content-type")}
    return JSONResponse(content=masked, status_code=response.status_code, headers=headers)


app.include_router(advisor.router)
app.include_router(quote.router)
app.include_router(consent.router)
app.include_router(kyc.router)
app.include_router(orders.router)
app.include_router(staff.router)
app.include_router(full_story.router)
app.include_router(public.router)


@app.get("/health")
def health():
    return {"status": "ok"}
