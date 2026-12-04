from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.core.targets import normalize_rule, normalize_target_value

TargetType = Literal["domain", "ip", "cidr", "url", "email", "asn"]


class ScopeTargetRule(BaseModel):
    """Strict input schema for allowed_targets / excluded_targets entries."""

    model_config = ConfigDict(extra="forbid")

    type: TargetType
    value: str = Field(min_length=1, max_length=2048)
    include_subdomains: bool | None = Field(
        default=None,
        description="Only for type=domain; defaults to true for domains.",
    )
    note: str | None = Field(default=None, max_length=500)

    @field_validator("type", mode="before")
    @classmethod
    def normalize_type(cls, value):
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @model_validator(mode="after")
    def normalize_entry(self):
        rule = normalize_rule(
            self.type,
            self.value,
            self.include_subdomains,
            self.note,
        )
        self.value = rule.value
        self.include_subdomains = rule.include_subdomains
        self.note = rule.note
        return self


class TargetSpec(BaseModel):
    """A concrete target to check against a scope."""

    model_config = ConfigDict(extra="forbid")

    type: TargetType
    value: str = Field(min_length=1, max_length=2048)

    @field_validator("type", mode="before")
    @classmethod
    def normalize_type(cls, value):
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @model_validator(mode="after")
    def normalize_value(self):
        self.value = normalize_target_value(self.type, self.value)
        return self


class ScopeCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool_name: str | None = Field(default=None, min_length=1, max_length=100)
    target: TargetSpec | None = None


class ScopeIssueResponse(BaseModel):
    code: str
    message: str


class ScopeCheckResponse(BaseModel):
    scope_id: UUID
    allowed: bool
    status: str
    effective_status: str
    checked_at: datetime
    reasons: list[ScopeIssueResponse]
    warnings: list[ScopeIssueResponse]
