from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class ComponentStatus(BaseModel):
    status: Literal["online", "offline", "not_configured"]
    latency_ms: float | None = None
    error: str | None = None
    message: str | None = None


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    application: str
    version: str
    message: str
    timestamp: datetime
    components: dict[str, ComponentStatus]


class CpuUsage(BaseModel):
    percent: float
    logical_cores: int | None
    physical_cores: int | None


class MemoryUsage(BaseModel):
    total_bytes: int
    used_bytes: int
    available_bytes: int
    percent: float


class DiskUsage(BaseModel):
    path: str
    total_bytes: int
    used_bytes: int
    free_bytes: int
    percent: float


class ResourceSnapshot(BaseModel):
    cpu: CpuUsage
    memory: MemoryUsage
    disk: DiskUsage


class SystemStatusResponse(BaseModel):
    application: str
    version: str
    mode: Literal["local"] = "local"
    debug: bool
    timestamp: datetime
    components: dict[str, ComponentStatus]
    resources: ResourceSnapshot
