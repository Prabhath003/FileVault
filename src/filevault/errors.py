"""Domain errors mapped to consistent JSON error responses."""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    status_code: int = 400
    code: str = "bad_request"

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class ValidationFailedError(AppError):
    status_code = 422
    code = "validation_error"


class AuthenticationError(AppError):
    status_code = 401
    code = "unauthenticated"


class PermissionDeniedError(AppError):
    status_code = 403
    code = "forbidden"


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class GoneError(AppError):
    status_code = 410
    code = "gone"


class PayloadTooLargeError(AppError):
    status_code = 413
    code = "payload_too_large"


class QuotaExceededError(AppError):
    status_code = 507
    code = "quota_exceeded"


class RateLimitedError(AppError):
    status_code = 429
    code = "rate_limited"

    def __init__(self, message: str, retry_after: int) -> None:
        super().__init__(message, details={"retry_after": retry_after})
        self.retry_after = retry_after


class IntegrityFailureError(AppError):
    status_code = 500
    code = "integrity_failure"


class StreamCorruptedError(Exception):
    """Raised while a response body is already streaming and corruption is detected.

    Deliberately *not* an :class:`AppError`: headers are already sent, so the only safe
    reaction is to abort the connection rather than render a JSON error body.
    """
