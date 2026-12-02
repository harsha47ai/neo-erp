"""FastAPI application: one service with clear module boundaries."""

import uuid

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

import importlib

from neo_erp.common.errors import Conflict, DomainError, Forbidden, InvalidTransition
from neo_erp.common.errors import NotFound as DomainNotFound
from neo_erp.common.request_context import request_id_var
from neo_erp.config import get_settings
from neo_erp.db import init_db
from neo_erp.logging_config import configure_logging
from neo_erp.platform.products import PLATFORM_ROUTER_MODULES, parse_selection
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


def create_app(products: str | None = None) -> FastAPI:
    """Build the app for the selected products ("all" when not given: the Command Centre).

    Every app also serves the platform routes: health, audit log, approval queue,
    the agent desk and /platform/products.
    """
    selected = parse_selection(products if products is not None else get_settings().products)
    names = ", ".join(p.name for p in selected)
    app = FastAPI(
        title="Neo ERP",
        description=f"An agentic-first, open-source ERP. Products served here: {names}.",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.products = [p.key for p in selected]
    for module in PLATFORM_ROUTER_MODULES:
        app.include_router(importlib.import_module(module).router)
    for product in selected:
        for router in product.routers():
            app.include_router(router)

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
        return {
            "status": "ok",
            "products": app.state.products,
            "llm_provider": s.resolved_provider(),
            "model": s.model,
        }

    # The web front end: plain HTML, CSS and JavaScript served from the same app,
    # so it needs no build step and no cross-origin setup.
    app.mount("/ui", StaticFiles(directory=WEB_DIR, html=True), name="ui")

    @app.get("/", include_in_schema=False)
    def home():
        return RedirectResponse("/ui/")

    return app


app = create_app()
