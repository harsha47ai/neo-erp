"""FastAPI application: one service with clear module boundaries."""

import uuid

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from neo_erp.api import agent, audit, erp
from neo_erp.approvals import api as approval_queue_api
from neo_erp.common.errors import Conflict, DomainError, Forbidden, InvalidTransition
from neo_erp.common.errors import NotFound as DomainNotFound
from neo_erp.common.request_context import request_id_var
from neo_erp.config import get_settings
from neo_erp.db import init_db
from neo_erp.logging_config import configure_logging
from neo_erp.procurement import api as procurement_api
from neo_erp.services.errors import BusinessError, InsufficientStock, NotAllowed, NotFound

WEB_DIR = Path(__file__).parent / "web"

STATUS_FOR_ERROR = {NotFound: 404, InsufficientStock: 409, NotAllowed: 403}
STATUS_FOR_DOMAIN_ERROR = {DomainNotFound: 404, Forbidden: 403, Conflict: 409, InvalidTransition: 409}


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    init_db()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="Neo ERP",
        description=(
            "An agentic-first ERP: sales and inventory with an order desk agent, and procurement "
            "with an append-only audit log."
        ),
        version="0.1.0",
        lifespan=lifespan,
    )
    app.include_router(erp.router)
    app.include_router(agent.router)
    app.include_router(procurement_api.router)
    app.include_router(approval_queue_api.router)
    app.include_router(audit.router)

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        token = request_id_var.set(request_id)
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        response.headers["X-Request-ID"] = request_id
        return response

    @app.exception_handler(BusinessError)
    async def business_error(_: Request, exc: BusinessError):
        return JSONResponse(status_code=STATUS_FOR_ERROR.get(type(exc), 400), content=exc.to_dict())

    @app.exception_handler(DomainError)
    async def domain_error(_: Request, exc: DomainError):
        code = next((c for t, c in STATUS_FOR_DOMAIN_ERROR.items() if isinstance(exc, t)), 400)
        return JSONResponse(status_code=code, content={"detail": str(exc)})

    @app.get("/health", tags=["ops"])
    def health():
        s = get_settings()
        return {"status": "ok", "llm_provider": s.resolved_provider(), "model": s.model}

    # The web front end: plain HTML, CSS and JavaScript served from the same app,
    # so it needs no build step and no cross-origin setup.
    app.mount("/ui", StaticFiles(directory=WEB_DIR, html=True), name="ui")

    @app.get("/", include_in_schema=False)
    def home():
        return RedirectResponse("/ui/")

    return app


app = create_app()
