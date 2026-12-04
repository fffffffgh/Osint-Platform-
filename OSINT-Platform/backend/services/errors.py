from typing import Any


class ServiceError(Exception):
    """Domain/service error translated to an explained HTTP response."""

    status_code: int = 400
    code: str = "service_error"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        self.details = details


class NotFoundError(ServiceError):
    status_code = 404
    code = "not_found"


class ConflictError(ServiceError):
    status_code = 409
    code = "conflict"


class BusinessValidationError(ServiceError):
    status_code = 422
    code = "validation_error"
