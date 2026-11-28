import asyncio
import functools
import logging
from collections.abc import Callable
from typing import Any, TypeVar, cast

logger = logging.getLogger(__name__)
F = TypeVar("F", bound=Callable[..., Any])

# HTTP 4xx are client errors — retrying wastes quota and time.
_NON_RETRYABLE_STATUSES = frozenset({400, 401, 403, 404, 422})


def _is_retryable(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None)
    if status is None:
        status = getattr(exc, "status", None)
    if isinstance(status, int) and status in _NON_RETRYABLE_STATUSES:
        return False
    # These indicate a programming bug (bad LLM response shape, unexpected
    # None) — the caller should handle them explicitly, not us.
    return not isinstance(exc, (KeyError, TypeError, AttributeError))


def async_retry(max_attempts: int = 3, base_delay: float = 1.0) -> Callable[[F], F]:
    """Exponential backoff for *transient* failures only.

    ``max_attempts`` includes the initial attempt (so ``max_attempts=2``
    means one retry). Pass a function that does only I/O — any response
    parsing must live OUTSIDE the decorated function, so malformed responses
    propagate immediately instead of triggering a retry.
    """

    def decorator(func: F) -> F:
        @functools.wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            for attempt in range(max_attempts):
                try:
                    return await func(*args, **kwargs)
                except Exception as e:
                    if not _is_retryable(e):
                        raise
                    if attempt == max_attempts - 1:
                        raise
                    delay = base_delay * (2**attempt)
                    logger.warning(
                        "Transient failure (attempt %d/%d). Retrying in %.1fs. Error: %s",
                        attempt + 1,
                        max_attempts,
                        delay,
                        e,
                    )
                    await asyncio.sleep(delay)
            raise RuntimeError("async_retry: unreachable")

        return cast(F, wrapper)

    return decorator
