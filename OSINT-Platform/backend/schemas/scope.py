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

from backend.core.scope_management import compute_effective_status, ensure_aware
from backend.schemas.target import ScopeTargetRule

ScopeStatus = Literal[
    "draft",
    "active",
    "paused",
    "expired",
    "archived",
]

ScopeName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=200,
    ),
]

ToolName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=100,
    ),
]


def validate_timezone_aware(value: datetime | None, field_name: str) -> None:
    """
    Ensure datetime values contain an explicit timezone.
    Naive datetime values are not accepted.
    """
    if value is not None:
        ensure_aware(value, field_name)


def validate_period(
    starts_at: datetime | None,
    expires_at: datetime | None,
) -> None:
    if (
        starts_at is not None
        and expires_at is not None
        and expires_at <= starts_at
    ):
        raise ValueError("expires_at must be later than starts_at")


class ScopeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: ScopeName
    description: str | None = None

    allowed_targets: list[ScopeTargetRule] = Field(default_factory=list)
    excluded_targets: list[ScopeTargetRule] = Field(default_factory=list)
    allowed_tools: list[ToolName] = Field(default_factory=list)
    restrictions: dict[str, Any] = Field(default_factory=dict)

    starts_at: datetime | None = None
    expires_at: datetime | None = None

    status: Literal["draft"] = "draft"

    @model_validator(mode="after")
    def validate_scope(self):
        validate_timezone_aware(self.starts_at, "starts_at")
        validate_timezone_aware(self.expires_at, "expires_at")
        validate_period(self.starts_at, self.expires_at)
        return self


class ScopeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: ScopeName | None = None
    description: str | None = None

    allowed_targets: list[ScopeTargetRule] | None = None
    excluded_targets: list[ScopeTargetRule] | None = None
    allowed_tools: list[ToolName] | None = None

    restrictions: dict[str, Any] | None = None

    starts_at: datetime | None = None
    expires_at: datetime | None = None

    @model_validator(mode="after")
    def validate_update(self):
        for field in (
            "name",
            "allowed_targets",
            "excluded_targets",
            "allowed_tools",
            "restrictions",
        ):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")

        validate_timezone_aware(self.starts_at, "starts_at")
        validate_timezone_aware(self.expires_at, "expires_at")

        return self


class ScopeStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ScopeStatus


class ScopeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    case_id: UUID

    name: str
    description: str | None

    # Tolerant on read so legacy JSONB rows created before strict validation
    # keep serializing without data loss.
    allowed_targets: list[dict[str, Any]]
    excluded_targets: list[dict[str, Any]]
    allowed_tools: list[str]

    restrictions: dict[str, Any]

    starts_at: datetime | None
    expires_at: datetime | None

    status: ScopeStatus
    effective_status: ScopeStatus | None = None

    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None

    @model_validator(mode="after")
    def fill_effective_status(self):
        if self.effective_status is None:
            self.effective_status = compute_effective_status(
                self.status,
                self.expires_at,
            )
        return self


class ScopeListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ScopeResponse]
    total: int
    limit: int
    offset: int
