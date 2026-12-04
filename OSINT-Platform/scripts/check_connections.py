
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime


BASE_URL = os.environ.get("OSINT_BASE_URL", "http://127.0.0.1:8000")
TIMEOUT = 10
PAGE_SIZE = 100

results = []


def report(name: str, ok: bool, details: str = ""):
    results.append((name, ok, details))
    mark = "[PASS]" if ok else "[FAIL]"
    print(f"{mark} {name}" + (f" — {details}" if details else ""))


def request(path: str):
    url = BASE_URL.rstrip("/") + path

    req = urllib.request.Request(
        url,
        headers={"Accept": "application/json"},
    )

    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as response:
            raw = response.read()
            content_type = response.headers.get("Content-Type", "")

            if "json" in content_type.lower():
                try:
                    return response.status, json.loads(raw.decode("utf-8")), ""
                except Exception as error:
                    return response.status, None, f"JSON error: {error}"

            return response.status, None, "Response is not JSON"

    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", errors="replace")
        return error.code, None, body[:300]

    except Exception as error:
        return 0, None, str(error)


def get_all(path: str):
    all_items = []
    offset = 0

    while True:
        separator = "&" if "?" in path else "?"
        query = urllib.parse.urlencode({
            "limit": PAGE_SIZE,
            "offset": offset,
        })

        status, data, error = request(path + separator + query)

        if status != 200:
            return None, f"HTTP {status}: {error}"

        if isinstance(data, list):
            all_items.extend(data)
            break

        if not isinstance(data, dict) or not isinstance(data.get("items"), list):
            return None, "Unexpected collection response structure"

        items = data["items"]
        all_items.extend(items)

        total = data.get("total")

        if not items:
            break

        offset += len(items)

        if total is not None and offset >= total:
            break

        if len(items) < PAGE_SIZE:
            break

    return all_items, None


def main():
    print("=" * 68)
    print("OSINT PLATFORM — FULL CONNECTION DIAGNOSTICS")
    print(datetime.now().isoformat(timespec="seconds"))
    print(BASE_URL)
    print("=" * 68)

    # OpenAPI
    status, openapi, error = request("/openapi.json")

    valid = (
        status == 200
        and isinstance(openapi, dict)
        and isinstance(openapi.get("paths"), dict)
    )

    report("OpenAPI", valid, f"HTTP {status}")

    if not valid:
        finish()
        return

    paths = openapi["paths"]

    required_routes = [
        ("/api/health", "get"),
        ("/api/system/status", "get"),
        ("/api/audit", "get"),
        ("/api/projects/", "get"),
        ("/api/cases", "get"),
        ("/api/cases/{case_id}", "get"),
        ("/api/cases/{case_id}/scopes", "get"),
        ("/api/scopes/{scope_id}", "get"),
        ("/api/scopes/{scope_id}/status", "patch"),
        ("/api/scopes/{scope_id}/check", "post"),
    ]

    for path, method in required_routes:
        exists = path in paths and method in paths[path]
        report(
            f"Route {method.upper()} {path}",
            exists,
            "registered" if exists else "not found in OpenAPI",
        )

    # Swagger
    status, _, _ = request("/docs")
    report("Swagger UI", status == 200, f"HTTP {status}")

    # Health
    status, health, error = request("/api/health")

    backend_alive = (
        status in (200, 503)
        and isinstance(health, dict)
        and health.get("status") in ("ok", "degraded")
    )
    report(
        "Backend liveness",
        backend_alive,
        f"HTTP {status}, status={health.get('status')}" if backend_alive else str(error),
    )

    components = health.get("components", {}) if isinstance(health, dict) else {}
    for component_name in ("postgres", "redis"):
        component = components.get(component_name, {})
        online = component.get("status") == "online"
        latency = component.get("latency_ms")
        detail = (
            f"online ({latency} ms)"
            if online
            else f"offline — {component.get('error') or component.get('message') or 'no data'}"
        )
        report(f"Component {component_name}", online, detail)

    # System status
    sys_status, sys_data, sys_error = request("/api/system/status")
    sys_ok = (
        sys_status == 200
        and isinstance(sys_data, dict)
        and "resources" in sys_data
        and "components" in sys_data
    )
    report(
        "System status & resources",
        sys_ok,
        f"HTTP {sys_status}" if sys_ok else str(sys_error),
    )

    # Projects
    projects, error = get_all("/api/projects/")

    if projects is None:
        report("Projects collection", False, error)
        projects = []

    else:
        report(
            "Projects collection",
            True,
            f"received: {len(projects)}",
        )

    project_ids = {
        str(item["id"])
        for item in projects
        if isinstance(item, dict) and item.get("id")
    }

    report(
        "Projects JSON structure",
        all(
            isinstance(item, dict)
            and item.get("id")
            and item.get("name")
            for item in projects
        ),
        f"valid records: {len(project_ids)}",
    )

    # Cases
    cases, error = get_all("/api/cases")

    if cases is None:
        report("Cases collection", False, error)
        cases = []

    else:
        report(
            "Cases collection",
            True,
            f"received: {len(cases)}",
        )

    required_case_fields = {
        "id",
        "project_id",
        "title",
        "status",
    }

    cases_valid = all(
        isinstance(case, dict)
        and required_case_fields.issubset(case.keys())
        for case in cases
    )

    report(
        "Cases JSON structure",
        cases_valid,
        f"checked: {len(cases)}",
    )

    # Cases -> Projects
    broken_project_links = []

    for case in cases:
        project_id = str(case.get("project_id", ""))

        if project_id not in project_ids:
            broken_project_links.append(case.get("id"))

    report(
        "Relationship Cases -> Projects",
        len(broken_project_links) == 0,
        f"checked: {len(cases)}, broken: {len(broken_project_links)}",
    )

    for case_id in broken_project_links:
        print(f"    BROKEN CASE PROJECT LINK: {case_id}")

    # Individual Case endpoints
    for case in cases:
        case_id = str(case.get("id", ""))

        if not case_id:
            continue

        status, data, error = request(
            f"/api/cases/{urllib.parse.quote(case_id)}"
        )

        valid = (
            status == 200
            and isinstance(data, dict)
            and str(data.get("id")) == case_id
        )

        report(
            f"Case details {case_id[:8]}",
            valid,
            f"HTTP {status}" if not valid else "ID matches",
        )

    # Case -> Scopes -> Scope details
    total_scopes = 0
    broken_scope_links = 0
    failed_scope_details = 0

    for case in cases:
        case_id = str(case.get("id", ""))

        if not case_id:
            continue

        scope_path = (
            f"/api/cases/{urllib.parse.quote(case_id)}/scopes"
        )

        scopes, error = get_all(scope_path)

        if scopes is None:
            report(
                f"Scopes for case {case_id[:8]}",
                False,
                error,
            )
            continue

        report(
            f"Scopes for case {case_id[:8]}",
            True,
            f"received: {len(scopes)}",
        )

        for scope in scopes:
            total_scopes += 1

            if not isinstance(scope, dict):
                broken_scope_links += 1
                report("Scope structure", False, "record is not an object")
                continue

            scope_id = str(scope.get("id", ""))
            scope_case_id = str(scope.get("case_id", ""))

            # Проверка структуры
            required_scope_fields = {
                "id",
                "case_id",
                "name",
                "allowed_targets",
                "excluded_targets",
                "status",
            }

            structure_ok = required_scope_fields.issubset(scope.keys())

            report(
                f"Scope structure {scope_id[:8]}",
                structure_ok,
                "required fields present",
            )

            # Проверка связи Scope -> Case
            relation_ok = scope_case_id == case_id

            if not relation_ok:
                broken_scope_links += 1

            report(
                f"Relationship Scope -> Case {scope_id[:8]}",
                relation_ok,
                f"case_id={scope_case_id}",
            )

            # Проверка отдельного Scope endpoint
            if not scope_id:
                failed_scope_details += 1
                continue

            status, details, error = request(
                f"/api/scopes/{urllib.parse.quote(scope_id)}"
            )

            detail_ok = (
                status == 200
                and isinstance(details, dict)
                and str(details.get("id")) == scope_id
                and str(details.get("case_id")) == case_id
            )

            if not detail_ok:
                failed_scope_details += 1

            report(
                f"Scope details {scope_id[:8]}",
                detail_ok,
                f"HTTP {status}" if not detail_ok else "ID and case_id match",
            )

    report(
        "All Scope relationships",
        broken_scope_links == 0,
        f"scopes: {total_scopes}, broken: {broken_scope_links}",
    )

    report(
        "All Scope detail endpoints",
        failed_scope_details == 0,
        f"checked: {total_scopes}, failed: {failed_scope_details}",
    )

    print(f"\nВсего проектов: {len(projects)}")
    print(f"Всего расследований: {len(cases)}")
    print(f"Всего областей поиска: {total_scopes}")

    finish()


def finish():
    passed = sum(1 for _, ok, _ in results if ok)
    failed = sum(1 for _, ok, _ in results if not ok)

    print("\n" + "=" * 68)
    print("DIAGNOSTIC SUMMARY")
    print("=" * 68)
    print(f"PASS: {passed}")
    print(f"FAIL: {failed}")
    print(f"TOTAL: {passed + failed}")

    if failed:
        print("\nОбнаружены проблемы. Смотри строки [FAIL].")
        sys.exit(1)

    print("\nВсе проверки пройдены.")
    sys.exit(0)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    main()
