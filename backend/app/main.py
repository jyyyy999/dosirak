"""FastAPI 앱 진입점. 실행: `uvicorn app.main:app --reload` (backend/에서)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.blocks import load_blocks
from app.config import get_settings
from app.engine import api as engine_api
from app.engine import quiet, triggers
from app.records.validation import RecordValidationError
from app.routers import (
    agent_edit,
    agents,
    auth,
    blocks,
    collections,
    compose,
    friendly,
    lunchboxes,
    notification_actions,
    reports,
    schedule,
    settings,
    templates,
    today,
    transactions,
    usage,
)
from app.today import briefing


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    load_blocks()
    async with triggers.lifespan(app):
        briefing.register_job(triggers.scheduler)
        quiet.register_job(triggers.scheduler)
        yield


def create_app() -> FastAPI:
    app = FastAPI(title="dosirak API", version="0.1.0", lifespan=lifespan)
    app.state.device_registration_limiter = auth.DeviceRegistrationLimiter()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_settings().allowed_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(RecordValidationError)
    async def invalid_record(request: Request, exc: RecordValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": {"message": "기록 값이 올바르지 않습니다.", "errors": exc.errors}},
        )

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(compose.router)
    app.include_router(lunchboxes.router)
    app.include_router(auth.router)
    app.include_router(templates.router)
    app.include_router(agents.router)
    app.include_router(engine_api.router)
    app.include_router(blocks.router)
    app.include_router(agent_edit.router)
    app.include_router(friendly.router)
    app.include_router(transactions.router)
    app.include_router(schedule.courses_router)
    app.include_router(schedule.assignments_router)
    app.include_router(schedule.notifications_router)
    app.include_router(notification_actions.router)
    app.include_router(reports.router)
    app.include_router(usage.router)
    app.include_router(collections.router)
    app.include_router(settings.router)
    app.include_router(today.router)
    return app


app = create_app()
