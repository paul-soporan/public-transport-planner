"""Standard-library logging instrumentation."""

import logging
from collections.abc import Callable
from functools import wraps
from time import perf_counter


def log_timed_calls[**P, R](func: Callable[P, R]) -> Callable[P, R]:
    """Log calls and successful results with elapsed execution time in ms."""
    logger = logging.getLogger(func.__module__)

    @wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        logger.info("calling %s", func.__qualname__)
        started_at = perf_counter()
        result = func(*args, **kwargs)
        elapsed_ms = (perf_counter() - started_at) * 1000
        logger.info(
            "%s returned %s in %.3f ms",
            func.__qualname__,
            type(result).__name__,
            elapsed_ms,
        )
        return result

    return wrapper
