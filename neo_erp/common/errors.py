"""Domain errors raised by service functions. The API layer maps them to HTTP status codes."""


class DomainError(Exception):
    """Base class for business-rule errors."""


class NotFound(DomainError):
    pass


class Conflict(DomainError):
    """The request is valid but clashes with current state (for example a duplicate code)."""


class InvalidTransition(DomainError):
    """A status change that the business rules do not allow."""


class Forbidden(DomainError):
    """The actor is not allowed to do this (for example an agent approving its own draft)."""
