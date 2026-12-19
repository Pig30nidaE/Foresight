import logging
from contextvars import ContextVar

# Uvicorn logs on response start, after the HTTP middleware has resolved the route.
access_route = ContextVar("access_route", default="<unmatched>")


def _route_only(record: logging.LogRecord) -> bool:
    # Keep Uvicorn's five AccessFormatter fields, never a raw URL or query string.
    if not isinstance(record.args, tuple) or len(record.args) != 5:
        return False
    client, method, _, version, status = record.args
    record.args = client, method, access_route.get(), version, status
    return True


def _skip_raw_limit_warning(record: logging.LogRecord) -> bool:
    # The access log already records the 429. SlowAPI repeats the unredacted path.
    return not str(record.msg).startswith("ratelimit ")


def configure_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    # HTTPX includes complete outbound URLs (including signed parameters) at INFO.
    for name in ("httpx", "httpcore"):
        logger = logging.getLogger(name)
        logger.setLevel(max(logging.WARNING, logger.getEffectiveLevel()))
    logging.getLogger("uvicorn.access").addFilter(_route_only)
    logging.getLogger("slowapi").addFilter(_skip_raw_limit_warning)
