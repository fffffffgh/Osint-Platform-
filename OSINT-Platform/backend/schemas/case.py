from datetime import datetime
from typing import Any, Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)


CaseStatus = Literal["draft", "active", "archived"]

CaseTitle = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
]


class CaseCreate(BaseModel):
    project_id: UUID
    title: CaseTitle
    description: str | None = None
    status: CaseStatus = "draft"
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class CaseUpdate(BaseModel):
    project_id: UUID | None = None
    title: CaseTitle | None = None
    description: str | None = None
    status: CaseStatus | None = None
    metadata_json: dict[str, Any] | None = None

    @model_validator(mode="after")
    def validate_non_nullable_fields(self):
        for field in ("project_id", "title", "status", "metadata_json"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")

        return self


class CaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    title: str
    description: str | None
    status: CaseStatus
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None


class CaseListResponse(BaseModel):
    items: list[CaseResponse]
    total: int
    limit: int
    offset: int
