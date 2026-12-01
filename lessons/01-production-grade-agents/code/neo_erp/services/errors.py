"""Business errors raised by the service layer.

Routes turn these into HTTP errors; the agent runner turns them into tool
errors the model can read and recover from.
"""


class BusinessError(Exception):
    code = "business_rule"

    def __init__(self, message: str, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def to_dict(self) -> dict:
        return {"error": self.code, "message": self.message, **({"details": self.details} if self.details else {})}


class NotFound(BusinessError):
    code = "not_found"


class InvalidRequest(BusinessError):
    code = "invalid_request"


class InsufficientStock(BusinessError):
    code = "insufficient_stock"


class NotAllowed(BusinessError):
    code = "not_allowed"
