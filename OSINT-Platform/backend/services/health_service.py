import logging
import time
from pathlib import Path

import psutil
import redis
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.config import settings
from backend.schemas.system import (
    ComponentStatus,
    CpuUsage,
    DiskUsage,
    MemoryUsage,
    ResourceSnapshot,
)

logger = logging.getLogger(__name__)


def _safe_error(exc: BaseException) -> str:
    """Return an error description without leaking DSN credentials."""
    if isinstance(exc, redis.RedisError):
        return f"Redis error ({type(exc).__name__})"
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return f"{type(exc).__name__}: unable to reach service"
    if isinstance(exc, OSError):
        return f"OS error ({type(exc).__name__})"
    # SQLAlchemy wraps driver errors whose text may echo connection params.
    orig = getattr(exc, "orig", None)
    if orig is not None:
        return f"Database driver error ({type(orig).__name__})"
    return f"{type(exc).__name__}"


def check_postgres(db: Session) -> ComponentStatus:
    started = time.perf_counter()
    try:
        db.execute(text("SELECT 1"))
        latency = round((time.perf_counter() - started) * 1000, 2)
        return ComponentStatus(status="online", latency_ms=latency)
    except Exception as exc:
        db.rollback()
        logger.warning("PostgreSQL health check failed: %r", exc)
        return ComponentStatus(
            status="offline",
            error=_safe_error(exc),
            message="PostgreSQL is unreachable. Check that the database is running.",
        )


def check_redis() -> ComponentStatus:
    started = time.perf_counter()
    client = None
    try:
        client = redis.Redis.from_url(
            settings.redis_url,
            socket_connect_timeout=settings.health_check_timeout,
            socket_timeout=settings.health_check_timeout,
        )
        client.ping()
        latency = round((time.perf_counter() - started) * 1000, 2)
        return ComponentStatus(status="online", latency_ms=latency)
    except Exception as exc:
        logger.warning("Redis health check failed: %r", exc)
        return ComponentStatus(
            status="offline",
            error=_safe_error(exc),
            message="Redis is unreachable. Check that Redis is running.",
        )
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                logger.debug("Failed to close Redis health-check client", exc_info=True)


def collect_resources(base_dir: Path) -> ResourceSnapshot:
    memory = psutil.virtual_memory()
    anchor = base_dir.anchor or str(base_dir)
    disk = psutil.disk_usage(anchor)

    return ResourceSnapshot(
        cpu=CpuUsage(
            percent=psutil.cpu_percent(interval=None),
            logical_cores=psutil.cpu_count(logical=True),
            physical_cores=psutil.cpu_count(logical=False),
        ),
        memory=MemoryUsage(
            total_bytes=memory.total,
            used_bytes=memory.used,
            available_bytes=memory.available,
            percent=memory.percent,
        ),
        disk=DiskUsage(
            path=anchor,
            total_bytes=disk.total,
            used_bytes=disk.used,
            free_bytes=disk.free,
            percent=disk.percent,
        ),
    )
