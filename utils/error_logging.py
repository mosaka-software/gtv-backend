"""Centralised error logging to analytics_errors table.

Call log_error() from any route handler. It never raises — if the DB write
fails the exception is swallowed so logging doesn't cascade into a new error.
"""

import logging
import traceback as tb

logger = logging.getLogger(__name__)


def log_error(
    error_type: str,
    error_message: str,
    endpoint: str | None = None,
    user_id: str | None = None,
    exc: Exception | None = None,
    properties: dict | None = None,
) -> None:
    try:
        from app.dependencies import db  # lazy to avoid circular imports

        stack_trace = None
        if exc is not None:
            formatted = tb.format_exc()
            if formatted and formatted.strip() != "NoneType: None":
                stack_trace = formatted

        db.analytics_errors.log_error(
            error_type=error_type,
            error_message=str(error_message)[:1000],
            stack_trace=stack_trace,
            endpoint=endpoint,
            user_id=user_id,
            properties=properties or {},
        )
    except Exception as log_exc:
        logger.error(f"[error_logging] Failed to persist error: {log_exc}")
