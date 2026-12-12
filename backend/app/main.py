import logging
import time
import uuid
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from . import db as database
from .config import settings
from .providers.ai import AIUnavailable
from .providers.channels import ProviderFailure
from .providers.files import FileFailure
from .api import auth, routes, webhooks, events

logger = logging.getLogger("social_inbox")
logger.setLevel(logging.INFO)
logger.propagate = False
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
requests = Counter("inbox_requests_total", "HTTP requests", ["method", "route", "status"])
duration = Histogram("inbox_request_seconds", "HTTP duration", ["route"])
app = FastAPI(title="Social Inbox API", version="0.1.0", docs_url="/docs" if settings().environment != "production" else None)
for router in (auth.router, routes.router, webhooks.router, events.router):
    app.include_router(router, prefix="/api/v1")


@app.middleware("http")
async def instrument(request: Request, call_next):
    request_id, start = str(uuid.uuid4()), time.monotonic()
    response = await call_next(request)
    route = request.scope.get("route")
    route_name = route.path if route else "unmatched"
    elapsed = time.monotonic() - start
    requests.labels(request.method, route_name, response.status_code).inc()
    duration.labels(route_name).observe(elapsed)
    response.headers.update({"X-Request-ID": request_id, "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin", "Cache-Control": "no-store"})
    logger.info('{"request_id":"%s","method":"%s","route":"%s","status":%d,"duration_ms":%.0f}', request_id, request.method, route_name, response.status_code, elapsed*1000)
    return response


@app.exception_handler(AIUnavailable)
async def ai_error(_, exc):
    return JSONResponse(status_code=503, content={"detail": "IA indisponible : " + str(exc), "manual_available": True})


@app.exception_handler(ProviderFailure)
async def provider_error(_, exc):
    return JSONResponse(status_code=503, content={"detail": exc.code, "retryable": exc.retryable})


@app.exception_handler(FileFailure)
async def file_error(_, exc):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(IntegrityError)
async def conflict_error(_, exc):
    return JSONResponse(status_code=409, content={"detail": "Conflit de données ou événement déjà traité. Rechargez la ressource."})


@app.get("/health/live", include_in_schema=False)
def live():
    return {"status": "ok"}


@app.get("/health/ready", include_in_schema=False)
def ready():
    with database.engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"database": "ok"}


@app.get("/metrics", include_in_schema=False)
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
