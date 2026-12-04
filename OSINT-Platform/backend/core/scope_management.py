"""
Scope Management domain logic (Core Engine).

Decides whether an operation fits a scope and always explains why an
operation is refused or delayed. Technical resource limits belong to the
Resource Manager (Stage 4), not here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from backend.core.targets import (
    NormalizedRule,
    normalize_rule,
    normalize_target_value,
    rule_matches,
)

SCOPE_STATUSES = frozenset({"draft", "active", "paused", "expired", "archived"})

ALLOWED_STATUS_TRANSITIONS: dict[str, frozenset[str]] = {
    "draft": frozenset({"active", "archived"}),
    "active": frozenset({"paused", "archived", "expired"}),
    "paused": frozenset({"active", "archived", "expired"}),
    "expired": frozenset({"active", "archived"}),
    "archived": frozenset(),
}


@dataclass(frozen=True)
class ScopeIssue:
    code: str
    message: str


@dataclass(frozen=True)
class ScopeEvaluation:
    allowed: bool
    status: str
    effective_status: str
    checked_at: datetime
    reasons: list[ScopeIssue] = field(default_factory=list)
    warnings: list[ScopeIssue] = field(default_factory=list)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def ensure_aware(value: datetime, field_name: str = "datetime") -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must include timezone information")
    return value


def compute_effective_status(
    status: str,
    expires_at: datetime | None,
    now: datetime | None = None,
) -> str:
    """Compute status at a point in time without mutating stored state on reads."""
    current = now or utc_now()
    if status == "archived":
        return "archived"
    if expires_at is not None and current >= ensure_aware(expires_at, "expires_at"):
        return "expired"
    return status


def validate_status_transition(
    current_status: str,
    new_status: str,
    *,
    expires_at: datetime | None,
    now: datetime | None = None,
) -> None:
    """Raise ValueError with an explanation if a status transition is invalid."""
    if new_status not in SCOPE_STATUSES:
        raise ValueError(f"Unknown scope status: {new_status!r}")

    if current_status == new_status:
        return

    allowed = ALLOWED_STATUS_TRANSITIONS.get(current_status, frozenset())
    if new_status not in allowed:
        allowed_text = ", ".join(sorted(allowed)) if allowed else "none (terminal status)"
        raise ValueError(
            f"Cannot change scope status from '{current_status}' to '{new_status}'. "
            f"Allowed transitions: {allowed_text}."
        )

    current = now or utc_now()

    if new_status == "active" and expires_at is not None:
        if current >= ensure_aware(expires_at, "expires_at"):
            raise ValueError(
                "Cannot activate a scope whose expires_at has already passed. "
                "Update expires_at to a future time first."
            )

    if new_status == "expired":
        if expires_at is None or current < ensure_aware(expires_at, "expires_at"):
            raise ValueError(
                "Scope can be marked as expired only after expires_at has passed."
            )


def _parse_stored_rules(
    raw_rules: list[Any],
    list_name: str,
    warnings: list[ScopeIssue],
) -> list[NormalizedRule]:
    """
    Parse stored JSONB rules tolerantly so pre-existing rows never crash reads
    or checks. Malformed legacy rules produce explicit warnings and do not match.
    """
    parsed: list[NormalizedRule] = []
    if not isinstance(raw_rules, list):
        warnings.append(
            ScopeIssue(
                code="invalid_scope_rule_list",
                message=f"{list_name} is not a list; ignored during evaluation.",
            )
        )
        return parsed

    for index, item in enumerate(raw_rules):
        if not isinstance(item, dict):
            warnings.append(
                ScopeIssue(
                    code="invalid_scope_rule",
                    message=f"{list_name}[{index}] is not an object; rule ignored.",
                )
            )
            continue

        target_type = item.get("type")
        raw_value = item.get("value")
        if not isinstance(target_type, str) or not isinstance(raw_value, str):
            warnings.append(
                ScopeIssue(
                    code="invalid_scope_rule",
                    message=(
                        f"{list_name}[{index}] must contain string 'type' and 'value'; "
                        "rule ignored."
                    ),
                )
            )
            continue

        try:
            parsed.append(
                normalize_rule(
                    target_type.strip().lower(),
                    raw_value,
                    item.get("include_subdomains"),
                    item.get("note"),
                )
            )
        except ValueError as exc:
            warnings.append(
                ScopeIssue(
                    code="invalid_scope_rule",
                    message=f"{list_name}[{index}] is invalid ({exc}); rule ignored.",
                )
            )

    return parsed


def evaluate_scope(
    *,
    status: str,
    starts_at: datetime | None,
    expires_at: datetime | None,
    allowed_targets: list[Any],
    excluded_targets: list[Any],
    allowed_tools: list[str],
    tool_name: str | None = None,
    target_type: str | None = None,
    target_value: str | None = None,
    now: datetime | None = None,
) -> ScopeEvaluation:
    """
    Evaluate whether a job may run under this scope.

    Empty allowed_targets / allowed_tools mean "no restriction" (excluding
    excluded_targets, status, and time window). All refusal reasons are
    collected at once so the user gets a complete explanation.
    """
    current = now or utc_now()
    ensure_aware(current, "now")

    reasons: list[ScopeIssue] = []
    warnings: list[ScopeIssue] = []

    effective_status = compute_effective_status(status, expires_at, current)

    if effective_status != "active":
        if effective_status == "draft":
            reasons.append(
                ScopeIssue(
                    code="scope_draft",
                    message="Scope is in 'draft' status. Activate it before running jobs.",
                )
            )
        elif effective_status == "paused":
            reasons.append(
                ScopeIssue(
                    code="scope_paused",
                    message="Scope is paused. Resume it before running jobs.",
                )
            )
        elif effective_status == "expired":
            when = f" at {expires_at.isoformat()}" if expires_at is not None else ""
            reasons.append(
                ScopeIssue(
                    code="scope_expired",
                    message=f"Scope has expired{when}. Extend expires_at or use another scope.",
                )
            )
        elif effective_status == "archived":
            reasons.append(
                ScopeIssue(
                    code="scope_archived",
                    message="Scope is archived and cannot be used for new jobs.",
                )
            )
        else:
            reasons.append(
                ScopeIssue(
                    code="scope_invalid_status",
                    message=f"Scope has unsupported status '{status}'.",
                )
            )
    elif starts_at is not None and current < ensure_aware(starts_at, "starts_at"):
        reasons.append(
            ScopeIssue(
                code="scope_not_started",
                message=(
                    f"Scope time window has not started yet; "
                    f"starts at {starts_at.isoformat()}."
                ),
            )
        )

    if tool_name is not None:
        normalized_tool = tool_name.strip()
        if not normalized_tool:
            reasons.append(
                ScopeIssue(code="invalid_tool", message="Tool name cannot be empty.")
            )
        elif allowed_tools:
            allowed_set = {
                str(tool).strip().casefold() for tool in allowed_tools if str(tool).strip()
            }
            if normalized_tool.casefold() not in allowed_set:
                allowed_list = ", ".join(allowed_tools)
                reasons.append(
                    ScopeIssue(
                        code="tool_not_allowed",
                        message=(
                            f"Tool '{tool_name}' is not allowed by this scope. "
                            f"Allowed tools: {allowed_list}."
                        ),
                    )
                )

    if (target_type is None) != (target_value is None):
        reasons.append(
            ScopeIssue(
                code="invalid_target",
                message="Both target_type and target_value must be provided together.",
            )
        )
    elif target_type is not None and target_value is not None:
        norm_type = target_type.strip().lower()
        try:
            norm_value = normalize_target_value(norm_type, target_value)
        except ValueError as exc:
            reasons.append(ScopeIssue(code="invalid_target", message=str(exc)))
        else:
            excluded_rules = _parse_stored_rules(
                excluded_targets, "excluded_targets", warnings
            )
            allowed_rules = _parse_stored_rules(
                allowed_targets, "allowed_targets", warnings
            )

            matched_exclusion = next(
                (
                    rule
                    for rule in excluded_rules
                    if rule_matches(rule, norm_type, norm_value, for_exclusion=True)
                ),
                None,
            )
            if matched_exclusion is not None:
                reasons.append(
                    ScopeIssue(
                        code="target_excluded",
                        message=(
                            f"Target '{norm_type}:{norm_value}' matches excluded "
                            f"{matched_exclusion.type} '{matched_exclusion.value}'."
                        ),
                    )
                )

            # Empty allowed_targets imposes no restriction; a non-empty list
            # (even if all its legacy rules were malformed) requires a match.
            if allowed_targets:
                matched_allow = any(
                    rule_matches(rule, norm_type, norm_value, for_exclusion=False)
                    for rule in allowed_rules
                )
                if not matched_allow:
                    reasons.append(
                        ScopeIssue(
                            code="target_not_allowed",
                            message=(
                                f"Target '{norm_type}:{norm_value}' does not match "
                                "any rule in allowed_targets."
                            ),
                        )
                    )

    return ScopeEvaluation(
        allowed=not reasons,
        status=status,
        effective_status=effective_status,
        checked_at=current,
        reasons=reasons,
        warnings=warnings,
    )
