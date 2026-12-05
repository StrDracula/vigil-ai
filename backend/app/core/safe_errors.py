"""Safe error summaries for logs, persisted failures, and API responses."""

from typing import Any
from fastapi.exceptions import RequestValidationError

def safe_error_summary(exc: Exception) -> str:
    """Return a stable error category without user data or driver details."""
    if isinstance(exc, RequestValidationError):
        return "Request validation failed; field details withheld."
    return f"{type(exc).__name__}; details withheld."


def public_validation_errors(exc: Any) -> list[dict[str, Any]]:
    """Keep field locations and error types while removing inputs and raw messages."""
    safe_errors: list[dict[str, Any]] = []
    for error in exc.errors():
        safe_errors.append(
            {
                "loc": tuple(str(part) for part in error.get("loc", ())),
                "type": str(error.get("type", "value_error")),
                "msg": (
                    "Malformed JSON request body."
                    if error.get("type") == "json_invalid"
                    else "Invalid value."
                ),
            }
        )
    return safe_errors
