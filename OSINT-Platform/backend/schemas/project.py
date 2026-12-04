from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

ProjectName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
]


class ProjectCreate(BaseModel):
    name: ProjectName
    description: str | None = None
    settings_json: dict[str, Any] = Field(default_factory=dict)
    categories: list[str] = Field(default_factory=list)


class ProjectUpdate(BaseModel):
    name: ProjectName | None = None
    description: str | None = None
    settings_json: dict[str, Any] | None = None
    categories: list[str] | None = None

    @model_validator(mode="after")
    def validate_fields(self):
        for field in ("name", "settings_json", "categories"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    settings_json: dict[str, Any]
    categories: list[str]
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None


class ProjectListResponse(BaseModel):
    items: list[ProjectResponse]
    total: int
    limit: int
    offset: int
