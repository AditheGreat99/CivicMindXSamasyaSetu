from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from .config import get_settings
from .routers import health, submissions, dashboard
import logging
import uuid

settings = get_settings()

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

origins = (
    settings.allowed_origins.split(",")
    if settings.allowed_origins
    else ["http://localhost:3000"]
)

app = FastAPI(
    title="People's Priorities API",
    description="AI for Constituency Development Planning",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-Request-Id",
        "X-CSRF-Token",
    ],
)

@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request_id = request.headers.get("X-Request-Id") or str(uuid.uuid4())
    logger = logging.getLogger("uvicorn.access")
    logger = logging.LoggerAdapter(logger, {"request_id": request_id})
    response = await call_next(request)
    response.headers["X-Request-Id"] = request_id
    return response


app.include_router(health.router)
app.include_router(submissions.router)
app.include_router(dashboard.router)


@app.on_event("startup")
async def startup():
    logging.info(f"Starting People's Priorities API in {settings.app_env} mode")
