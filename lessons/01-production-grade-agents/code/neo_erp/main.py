"""FastAPI application."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from neo_erp.api import agent, erp
from neo_erp.config import get_settings
from neo_erp.db import init_db
from neo_erp.logging_config import configure_logging
from neo_erp.services.errors import BusinessError, InsufficientStock, NotAllowed, NotFound

WEB_DIR = Path(__file__).parent / "web"

STATUS_FOR_ERROR = {NotFound: 404, InsufficientStock: 409, NotAllowed: 403}


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    init_db()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="Neo ERP - lesson 01: production-grade agents",
        description="A small sales and inventory app with an order desk agent on top.",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.include_router(erp.router)
    app.include_router(agent.router)

    @app.exception_handler(BusinessError)
    async def business_error(_: Request, exc: BusinessError):
        return JSONResponse(status_code=STATUS_FOR_ERROR.get(type(exc), 400), content=exc.to_dict())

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
