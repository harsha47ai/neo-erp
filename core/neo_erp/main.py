"""Neo ERP core service: one FastAPI app with clear module boundaries.

docs/architecture.md leans towards "one service with modules to start", so
procurement is a module (neo_erp.procurement) inside one app. Other modules
(finance, inventory, ...) will be added the same way.
"""

import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from neo_erp import audit_api
from neo_erp.approvals import api as approvals_api
from neo_erp.api_deps import SessionDep
from neo_erp.common.errors import Conflict, DomainError, Forbidden, InvalidTransition, NotFound
from neo_erp.common.request_context import request_id_var
from neo_erp.procurement import api as procurement_api

app = FastAPI(
    title="Neo ERP core",
    version="0.1.0",
    description="System of record for Neo ERP. Every change is written to an append-only audit log.",
)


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


_STATUS_FOR_ERROR = {NotFound: 404, Forbidden: 403, Conflict: 409, InvalidTransition: 409}


@app.exception_handler(DomainError)
async def domain_error_handler(request: Request, exc: DomainError) -> JSONResponse:
    code = next((c for t, c in _STATUS_FOR_ERROR.items() if isinstance(exc, t)), 400)
    return JSONResponse(status_code=code, content={"detail": str(exc)})


@app.get("/health", tags=["meta"])
def health(session: SessionDep) -> dict[str, str]:
    session.execute(text("SELECT 1"))
    return {"status": "ok"}


app.include_router(procurement_api.router)
app.include_router(approvals_api.router)
app.include_router(audit_api.router)
