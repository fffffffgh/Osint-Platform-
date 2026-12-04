from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

AuditEntityType = Literal["project", "case", "scope"]
AuditAction = Literal[
    "create",
    "update",
    "status_change",
    "soft_delete",
    "restore",
    "hard_delete",
]


class AuditEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    occurred_at: datetime
    actor: str
    action: str
    entity_type: str
    entity_id: UUID
    project_id: UUID | None
    case_id: UUID | None
    details: dict[str, Any]


class AuditEventListResponse(BaseModel):
    items: list[AuditEventResponse]
    total: int
    limit: int
    offset: int
