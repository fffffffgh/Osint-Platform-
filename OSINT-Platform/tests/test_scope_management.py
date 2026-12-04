from datetime import datetime, timedelta, timezone

import pytest

from backend.core.scope_management import (
    compute_effective_status,
    evaluate_scope,
    validate_status_transition,
)

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)


def _evaluate(**overrides):
    params = {
        "status": "active",
        "starts_at": None,
        "expires_at": None,
        "allowed_targets": [],
        "excluded_targets": [],
        "allowed_tools": [],
        "now": NOW,
    }
    params.update(overrides)
    return evaluate_scope(**params)


def test_empty_scope_is_unrestricted_but_honors_exclusions():
    result = _evaluate(tool_name="shodan", target_type="domain", target_value="any.org")
    assert result.allowed is True
    assert result.reasons == []

    excluded = _evaluate(
        allowed_targets=[],
        excluded_targets=[{"type": "cidr", "value": "10.0.0.0/8"}],
        target_type="ip",
        target_value="10.1.2.3",
    )
    assert excluded.allowed is False
    assert [r.code for r in excluded.reasons] == ["target_excluded"]


@pytest.mark.parametrize(
    ("status", "code"),
    [
        ("draft", "scope_draft"),
        ("paused", "scope_paused"),
        ("archived", "scope_archived"),
        ("expired", "scope_expired"),
    ],
)
def test_non_active_statuses_refuse_with_reason(status, code):
    result = _evaluate(status=status)
    assert result.allowed is False
    assert code in {r.code for r in result.reasons}


def test_time_window_not_started_and_expired():
    future = _evaluate(starts_at=NOW + timedelta(hours=1))
    assert future.allowed is False
    assert [r.code for r in future.reasons] == ["scope_not_started"]

    expired = _evaluate(expires_at=NOW - timedelta(seconds=1))
    assert expired.allowed is False
    assert expired.effective_status == "expired"
    assert [r.code for r in expired.reasons] == ["scope_expired"]


def test_archived_stays_archived_even_after_expiry():
    assert compute_effective_status("archived", NOW - timedelta(days=1), NOW) == "archived"


def test_allowed_tools_case_insensitive():
    ok = _evaluate(allowed_tools=["Shodan", "amass"], tool_name="  shodan ")
    assert ok.allowed is True

    denied = _evaluate(allowed_tools=["amass"], tool_name="shodan")
    assert denied.allowed is False
    assert [r.code for r in denied.reasons] == ["tool_not_allowed"]


def test_collects_all_reasons_at_once():
    result = _evaluate(
        status="paused",
        allowed_tools=["amass"],
        excluded_targets=[{"type": "domain", "value": "example.com"}],
        tool_name="shodan",
        target_type="domain",
        target_value="sub.example.com",
    )
    codes = {r.code for r in result.reasons}
    assert result.allowed is False
    assert codes == {"scope_paused", "tool_not_allowed", "target_excluded"}


def test_exclusion_wins_over_allowlist():
    result = _evaluate(
        allowed_targets=[{"type": "domain", "value": "example.com"}],
        excluded_targets=[{"type": "domain", "value": "internal.example.com"}],
        target_type="domain",
        target_value="internal.example.com",
    )
    assert result.allowed is False
    assert [r.code for r in result.reasons] == ["target_excluded"]


def test_outside_allowlist_is_explained():
    result = _evaluate(
        allowed_targets=[{"type": "domain", "value": "example.com"}],
        target_type="domain",
        target_value="other.org",
    )
    assert result.allowed is False
    assert [r.code for r in result.reasons] == ["target_not_allowed"]


def test_legacy_malformed_rules_warn_instead_of_crashing():
    result = _evaluate(
        allowed_targets=[
            {"unexpected": "legacy"},
            "not-a-dict",
            {"type": "domain", "value": "Example.COM"},
        ],
        excluded_targets=[{"type": "ip", "value": "not-an-ip"}],
        target_type="domain",
        target_value="sub.example.com",
    )
    assert result.allowed is True
    assert len(result.warnings) == 3
    assert all(w.code == "invalid_scope_rule" for w in result.warnings)

    # Non-empty allowlist whose rules are all malformed fails closed.
    fail_closed = _evaluate(
        allowed_targets=[{"bad": True}],
        target_type="domain",
        target_value="example.com",
    )
    assert fail_closed.allowed is False
    assert "target_not_allowed" in {r.code for r in fail_closed.reasons}


@pytest.mark.parametrize(
    ("current", "target"),
    [
        ("draft", "active"),
        ("draft", "archived"),
        ("active", "paused"),
        ("active", "archived"),
        ("paused", "active"),
        ("paused", "archived"),
        ("expired", "archived"),
    ],
)
def test_valid_status_transitions(current, target):
    validate_status_transition(current, target, expires_at=None, now=NOW)


@pytest.mark.parametrize(
    ("current", "target"),
    [
        ("active", "draft"),
        ("paused", "draft"),
        ("draft", "paused"),
        ("archived", "active"),
        ("archived", "draft"),
    ],
)
def test_invalid_status_transitions(current, target):
    with pytest.raises(ValueError):
        validate_status_transition(current, target, expires_at=None, now=NOW)


def test_cannot_activate_after_expiry():
    with pytest.raises(ValueError, match="already passed"):
        validate_status_transition(
            "paused", "active", expires_at=NOW - timedelta(minutes=1), now=NOW
        )


def test_cannot_manually_expire_before_deadline():
    with pytest.raises(ValueError, match="only after expires_at"):
        validate_status_transition(
            "active", "expired", expires_at=NOW + timedelta(hours=1), now=NOW
        )


def test_naive_now_rejected():
    with pytest.raises(ValueError, match="timezone"):
        _evaluate(now=datetime(2026, 12, 4, 12, 0))
