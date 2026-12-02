"""Per-request context (the request id), so audit entries can be traced back to an API call."""

from contextvars import ContextVar

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
