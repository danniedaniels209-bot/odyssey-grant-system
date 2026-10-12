import logging
import time
from functools import wraps

log = logging.getLogger("utils.retry")


def retry(times: int = 3, delay: float = 2, backoff: float = 2, exceptions=(Exception,)):
    """Retry a flaky call (network timeout, transient 5xx) with exponential backoff."""

    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            attempt = 0
            current_delay = delay
            while True:
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    attempt += 1
                    if attempt >= times:
                        raise
                    log.warning(
                        "%s failed (attempt %d/%d): %s — retrying in %.1fs",
                        func.__name__, attempt, times, e, current_delay,
                    )
                    time.sleep(current_delay)
                    current_delay *= backoff

        return wrapper

    return decorator
