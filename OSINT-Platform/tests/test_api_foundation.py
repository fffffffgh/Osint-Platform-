from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from backend.schemas.system import ComponentStatus


def create_project(client, name="Test Project"):
    response = client.post("/api/projects/", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()


def create_case(client, project_id, title="Test Case"):
    response = client.post(
        "/api/cases", json={"project_id": project_id, "title": title}
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_scope(client, case_id, **overrides):
    payload = {"name": "Main Scope", **overrides}
    response = client.post(f"/api/cases/{case_id}/scopes", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


# --- Health & system status ---


def test_health_reports_postgres_online_and_redis_offline(client):
    # Sandbox / dev machine without Redis running -> degraded 503, explained.
    response = client.get("/api/health")
    assert response.status_code == 503
    data = response.json()
    assert data["status"] == "degraded"
    assert data["application"] == "OSINT Platform"
    assert data["components"]["postgres"]["status"] == "online"
    assert data["components"]["postgres"]["latency_ms"] is not None
    assert data["components"]["redis"]["status"] == "offline"
    assert "osint_password" not in response.text


def test_health_ok_when_dependencies_online(client, monkeypatch):
    from backend.api import health as health_module

    monkeypatch.setattr(
        health_module.health_service,
        "check_redis",
        lambda: ComponentStatus(status="online", latency_ms=0.5),
    )
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["components"]["redis"]["status"] == "online"


def test_system_status_exposes_resources_and_workers_placeholder(client):
    response = client.get("/api/system/status")
    assert response.status_code == 200
    data = response.json()
    assert data["mode"] == "local"
    assert data["components"]["backend"]["status"] == "online"
    assert data["components"]["workers"]["status"] == "not_configured"
    assert data["resources"]["memory"]["total_bytes"] > 0
    assert data["resources"]["disk"]["free_bytes"] >= 0


def test_dashboard_and_static_served(client):
    page = client.get("/")
    assert page.status_code == 200
    assert "OSINT Platform" in page.text
    js = client.get("/static/js/app.js")
    assert js.status_code == 200


# --- Projects, soft delete, RESTRICT ---


def test_project_list_paginated_and_soft_delete_restore(client):
    project = create_project(client, "  Alpha  ")
    assert project["name"] == "Alpha"
    assert project["deleted_at"] is None

    listing = client.get("/api/projects/").json()
    assert listing["total"] == 1
    assert listing["items"][0]["id"] == project["id"]

    case = create_case(client, project["id"])
    conflict = client.delete(f"/api/projects/{project['id']}")
    assert conflict.status_code == 409
    body = conflict.json()
    assert body["code"] == "project_has_active_cases"
    assert body["context"]["active_cases"] == 1

    # Soft-delete the case first, then the project is allowed.
    assert client.delete(f"/api/cases/{case['id']}").status_code == 204
    assert client.delete(f"/api/projects/{project['id']}").status_code == 204
    assert client.get(f"/api/projects/{project['id']}").status_code == 404

    only_deleted = client.get("/api/projects/?deleted=only").json()
    assert only_deleted["total"] == 1

    # Case hidden under deleted project cannot be restored before project.
    blocked = client.post(f"/api/cases/{case['id']}/restore")
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "parent_project_deleted"

    restored = client.post(f"/api/projects/{project['id']}/restore")
    assert restored.status_code == 200
    assert restored.json()["deleted_at"] is None

    # Case remains soft-deleted until explicitly restored.
    assert client.get(f"/api/cases/{case['id']}").status_code == 404
    assert client.post(f"/api/cases/{case['id']}/restore").status_code == 200
    assert client.get(f"/api/cases/{case['id']}").status_code == 200


def test_case_search_escapes_like_wildcards(client):
    project = create_project(client)
    create_case(client, project["id"], "100% coverage")
    create_case(client, project["id"], "100X coverage")

    result = client.get("/api/cases", params={"search": "100%"}).json()
    assert result["total"] == 1
    assert result["items"][0]["title"] == "100% coverage"


def test_cannot_move_case_to_deleted_project(client):
    p1 = create_project(client, "P1")
    p2 = create_project(client, "P2")
    case = create_case(client, p1["id"])

    assert client.delete(f"/api/projects/{p2['id']}").status_code == 204
    response = client.put(f"/api/cases/{case['id']}", json={"project_id": p2["id"]})
    assert response.status_code == 404
    assert response.json()["code"] == "project_not_found"


# --- Scope validation, lifecycle, checks ---


def test_scope_normalizes_targets_and_runs_full_lifecycle(client):
    project = create_project(client)
    case = create_case(client, project["id"])
    scope = create_scope(
        client,
        case["id"],
        allowed_targets=[
            {"type": "domain", "value": "*.Example.COM."},
            {"type": "cidr", "value": "203.0.113.0/24"},
        ],
        excluded_targets=[
            {"type": "domain", "value": "internal.example.com"},
            {"type": "ip", "value": "203.0.113.10"},
        ],
        allowed_tools=["amass", "shodan"],
    )

    assert scope["status"] == "draft"
    assert scope["effective_status"] == "draft"
    assert scope["allowed_targets"][0] == {
        "type": "domain",
        "value": "example.com",
        "include_subdomains": True,
        "note": None,
    }

    check_url = f"/api/scopes/{scope['id']}/check"
    draft_check = client.post(
        check_url,
        json={"tool_name": "amass", "target": {"type": "domain", "value": "a.example.com"}},
    ).json()
    assert draft_check["allowed"] is False
    assert draft_check["reasons"][0]["code"] == "scope_draft"

    # Activate
    status_resp = client.patch(
        f"/api/scopes/{scope['id']}/status", json={"status": "active"}
    )
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "active"

    allowed = client.post(
        check_url,
        json={"tool_name": "AMASS", "target": {"type": "url", "value": "https://a.example.com:443/"}},
    ).json()
    assert allowed["allowed"] is True
    assert allowed["reasons"] == []

    excluded = client.post(
        check_url,
        json={"target": {"type": "domain", "value": "internal.example.com"}},
    ).json()
    assert excluded["allowed"] is False
    assert [r["code"] for r in excluded["reasons"]] == ["target_excluded"]

    outside = client.post(
        check_url,
        json={"target": {"type": "domain", "value": "evil.org"}},
    ).json()
    assert [r["code"] for r in outside["reasons"]] == ["target_not_allowed"]

    bad_tool = client.post(check_url, json={"tool_name": "spiderfoot"}).json()
    assert [r["code"] for r in bad_tool["reasons"]] == ["tool_not_allowed"]

    # Invalid transition back to draft -> 409 explained.
    back = client.patch(
        f"/api/scopes/{scope['id']}/status", json={"status": "draft"}
    )
    assert back.status_code == 409
    assert back.json()["code"] == "invalid_status_transition"

    # Pause -> resume -> archive; archived is read-only & terminal.
    assert client.patch(
        f"/api/scopes/{scope['id']}/status", json={"status": "paused"}
    ).status_code == 200
    assert client.patch(
        f"/api/scopes/{scope['id']}/status", json={"status": "active"}
    ).status_code == 200
    assert client.patch(
        f"/api/scopes/{scope['id']}/status", json={"status": "archived"}
    ).status_code == 200

    edit_archived = client.put(f"/api/scopes/{scope['id']}", json={"name": "New"})
    assert edit_archived.status_code == 409
    unarchive = client.patch(
        f"/api/scopes/{scope['id']}/status", json={"status": "active"}
    )
    assert unarchive.status_code == 409


def test_scope_effective_expired_and_reactivation_guard(client):
    project = create_project(client)
    case = create_case(client, project["id"])
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    earlier = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()

    scope = create_scope(
        client, case["id"], starts_at=earlier, expires_at=past
    )
    # Stored status becomes active is impossible once expires_at passed.
    resp = client.patch(f"/api/scopes/{scope['id']}/status", json={"status": "active"})
    assert resp.status_code == 409

    # Activate first with future expiry, then let time pass.
    future = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    scope2 = create_scope(client, case["id"], expires_at=future)
    client.patch(f"/api/scopes/{scope2['id']}/status", json={"status": "active"})
    client.put(f"/api/scopes/{scope2['id']}", json={"expires_at": past})

    fetched = client.get(f"/api/scopes/{scope2['id']}").json()
    assert fetched["status"] == "active"
    assert fetched["effective_status"] == "expired"

    check = client.post(f"/api/scopes/{scope2['id']}/check", json={}).json()
    assert check["allowed"] is False
    assert check["effective_status"] == "expired"
    assert [r["code"] for r in check["reasons"]] == ["scope_expired"]


@pytest.mark.parametrize(
    "bad_rule",
    [
        {"type": "cidr", "value": "192.168.1.5/24"},
        {"type": "domain", "value": "http://example.com"},
        {"type": "ip", "value": "1.1.1.1", "include_subdomains": True},
        {"type": "phone", "value": "+123"},
        {"type": "domain", "value": "example.com", "extra": 1},
    ],
)
def test_scope_create_rejects_invalid_rules(client, bad_rule):
    project = create_project(client)
    case = create_case(client, project["id"])
    response = client.post(
        f"/api/cases/{case['id']}/scopes",
        json={"name": "Bad", "allowed_targets": [bad_rule]},
    )
    assert response.status_code == 422


def test_scope_update_rejects_null_for_non_nullable_lists(client):
    project = create_project(client)
    case = create_case(client, project["id"])
    scope = create_scope(client, case["id"])

    response = client.put(f"/api/scopes/{scope['id']}", json={"allowed_targets": None})
    assert response.status_code == 422


# --- Cascade visibility & restore semantics ---


def test_case_soft_delete_hides_scopes_and_restore_preserves_individual_deletions(client):
    project = create_project(client)
    case = create_case(client, project["id"])
    scope_keep = create_scope(client, case["id"], name="Kept")
    scope_deleted = create_scope(client, case["id"], name="Individually deleted")

    assert client.delete(f"/api/scopes/{scope_deleted['id']}").status_code == 204
    assert client.delete(f"/api/cases/{case['id']}").status_code == 204

    assert client.get(f"/api/scopes/{scope_keep['id']}").status_code == 404
    assert client.get(f"/api/cases/{case['id']}/scopes").status_code == 404

    # Individually deleted scope cannot be restored while parent case is deleted.
    blocked = client.post(f"/api/scopes/{scope_deleted['id']}/restore")
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "parent_deleted"

    assert client.post(f"/api/cases/{case['id']}/restore").status_code == 200

    scopes = client.get(f"/api/cases/{case['id']}/scopes").json()
    assert scopes["total"] == 1
    assert scopes["items"][0]["id"] == scope_keep["id"]

    deleted_scopes = client.get(
        f"/api/cases/{case['id']}/scopes", params={"deleted": "only"}
    ).json()
    assert deleted_scopes["total"] == 1
    assert deleted_scopes["items"][0]["id"] == scope_deleted["id"]


# --- Audit log ---


def test_audit_trail_records_create_update_status_delete_restore(client):
    project = create_project(client, "Audited")
    project = client.put(
        f"/api/projects/{project['id']}", json={"description": "First"}
    ).json()
    case = create_case(client, project["id"], "Case A")
    scope = create_scope(client, case["id"])
    client.patch(f"/api/scopes/{scope['id']}/status", json={"status": "active"})
    client.delete(f"/api/scopes/{scope['id']}")
    client.post(f"/api/scopes/{scope['id']}/restore")

    by_case = client.get("/api/audit", params={"case_id": case["id"]}).json()
    actions = [e["action"] for e in by_case["items"]]
    # Descending chronological order: newest first.
    assert actions == [
        "restore",
        "soft_delete",
        "status_change",
        "create",  # scope create
        "create",  # case create
    ]
    assert all(e["project_id"] == project["id"] for e in by_case["items"])
    assert all(e["actor"] == "local_user" for e in by_case["items"])

    project_events = client.get(
        "/api/audit",
        params={"entity_type": "project", "entity_id": project["id"]},
    ).json()
    assert project_events["total"] == 2
    update_event = project_events["items"][0]
    assert update_event["action"] == "update"
    assert update_event["details"]["changes"]["description"] == {
        "old": None,
        "new": "First",
    }


def test_legacy_jsonb_scope_rows_still_read_and_check(client):
    project = create_project(client)
    case = create_case(client, project["id"])

    from backend.database.session import SessionLocal

    import uuid

    scope_id = uuid.uuid4()
    with SessionLocal() as session:
        session.execute(
            text(
                "INSERT INTO scopes (id, case_id, name, status, allowed_targets) "
                "VALUES (:id, :case_id, 'Legacy', 'active', "
                'CAST(:rules AS jsonb))'
            ),
            {
                "id": scope_id,
                "case_id": case["id"],
                "rules": '[{"legacy": "free-form"}, {"type": "domain", "value": "Example.COM"}]',
            },
        )
        session.commit()

    fetched = client.get(f"/api/scopes/{scope_id}")
    assert fetched.status_code == 200
    assert fetched.json()["allowed_targets"][0] == {"legacy": "free-form"}

    check = client.post(
        f"/api/scopes/{scope_id}/check",
        json={"target": {"type": "domain", "value": "www.example.com"}},
    ).json()
    assert check["allowed"] is True
    assert len(check["warnings"]) == 1
    assert check["warnings"][0]["code"] == "invalid_scope_rule"
