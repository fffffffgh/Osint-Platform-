const STATUS_POLL_MS = 15000;
const DATA_POLL_MS = 30000;
const REQUEST_TIMEOUT_MS = 5000;

const ACTION_LABELS = {
    create: "Создание",
    update: "Изменение",
    status_change: "Смена статуса",
    soft_delete: "Мягкое удаление",
    restore: "Восстановление",
    hard_delete: "Физическое удаление",
};

const ENTITY_LABELS = {
    project: "Проект",
    case: "Расследование",
    scope: "Область поиска",
};

const CASE_STATUS_LABELS = {
    draft: "Черновик",
    active: "Активно",
    archived: "Архив",
};

const dateElement = document.getElementById("current-date");
const timeElement = document.getElementById("current-time");

function updateClock() {
    const now = new Date();

    if (dateElement) {
        dateElement.textContent = now.toLocaleDateString("ru-RU", {
            day: "numeric",
            month: "long",
            year: "numeric"
        });
    }

    if (timeElement) {
        timeElement.textContent = now.toLocaleTimeString("ru-RU");
    }
}

updateClock();
setInterval(updateClock, 1000);

function pluralize(count, forms) {
    const mod100 = Math.abs(count) % 100;
    const mod10 = mod100 % 10;
    if (mod100 > 10 && mod100 < 20) return forms[2];
    if (mod10 > 1 && mod10 < 5) return forms[1];
    if (mod10 === 1) return forms[0];
    return forms[2];
}

async function fetchJson(url) {
    const response = await fetch(url, {
        headers: { Accept: "application/json" },
        signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
    });
    if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
    }
    return response.json();
}

function setDot(element, state) {
    if (!element) return;
    element.classList.remove("online", "offline", "pending");
    element.classList.add(state);
}

function setBackendReachable(reachable, version) {
    setDot(
        document.getElementById("backend-connection-dot"),
        reachable ? "online" : "offline"
    );
    const text = document.getElementById("backend-connection-text");
    if (text) {
        text.textContent = reachable ? "Backend подключён" : "Backend недоступен";
    }
    if (version) {
        const footer = document.getElementById("sidebar-version");
        if (footer) footer.textContent = `OSINT Platform v${version}`;
    }
}

function renderComponent(name, component) {
    const dot = document.getElementById(`dot-${name}`);
    const label = document.getElementById(`status-${name}`);
    if (!dot || !label || !component) return;

    label.classList.remove("offline-text", "pending-text");

    if (component.status === "online") {
        setDot(dot, "online");
        label.textContent = component.latency_ms != null
            ? `ONLINE · ${component.latency_ms} ms`
            : "ONLINE";
        label.title = component.message || "Доступен";
    } else if (component.status === "not_configured") {
        setDot(dot, "pending");
        label.textContent = "NOT CONFIGURED";
        label.classList.add("pending-text");
        label.title = component.message || "Не настроен";
    } else {
        setDot(dot, "offline");
        label.textContent = "OFFLINE";
        label.classList.add("offline-text");
        label.title = component.message || component.error || "Недоступен";
    }
}

async function refreshSystemStatus() {
    try {
        const data = await fetchJson("/api/system/status");
        setBackendReachable(true, data.version);

        for (const name of ["backend", "postgres", "redis", "workers"]) {
            renderComponent(name, data.components[name]);
        }

        const postgresOk = data.components.postgres?.status === "online";
        const redisOk = data.components.redis?.status === "online";
        const healthy = postgresOk && redisOk;

        setDot(
            document.getElementById("system-indicator-dot"),
            healthy ? "online" : "offline"
        );
        const indicatorText = document.getElementById("system-indicator-text");
        if (indicatorText) {
            indicatorText.textContent = healthy
                ? "Система активна"
                : "Требуется внимание: БД или Redis недоступны";
        }

        if (data.resources) {
            const summary = document.getElementById("resources-summary");
            if (summary) {
                const cpu = Math.round(data.resources.cpu.percent);
                const ram = Math.round(data.resources.memory.percent);
                summary.textContent = `CPU ${cpu}% · RAM ${ram}%`;
            }
        }
    } catch (error) {
        setBackendReachable(false);
        setDot(document.getElementById("system-indicator-dot"), "offline");
        const indicatorText = document.getElementById("system-indicator-text");
        if (indicatorText) indicatorText.textContent = "Нет связи с Backend";

        renderComponent("backend", { status: "offline", error: error.message });
        for (const name of ["postgres", "redis"]) {
            const dot = document.getElementById(`dot-${name}`);
            const label = document.getElementById(`status-${name}`);
            setDot(dot, "pending");
            if (label) {
                label.textContent = "UNKNOWN";
                label.classList.add("pending-text");
            }
        }
    }
}

function renderCases(data) {
    const statCases = document.getElementById("stat-cases");
    const counter = document.getElementById("cases-counter");
    const list = document.getElementById("recent-cases-list");
    const empty = document.getElementById("cases-empty-state");

    if (statCases) statCases.textContent = String(data.total);
    if (counter) {
        counter.textContent = `${data.total} ${pluralize(data.total, ["запись", "записи", "записей"])}`;
    }
    if (!list || !empty) return;

    list.replaceChildren();

    if (!data.items || data.items.length === 0) {
        list.hidden = true;
        empty.hidden = false;
        return;
    }

    empty.hidden = true;
    list.hidden = false;

    for (const item of data.items) {
        const row = document.createElement("div");
        row.className = "case-list-item";

        const main = document.createElement("div");
        main.className = "case-list-main";

        const title = document.createElement("div");
        title.className = "case-list-title";
        title.textContent = item.title;

        const meta = document.createElement("div");
        meta.className = "case-list-meta";
        const created = item.created_at
            ? new Date(item.created_at).toLocaleString("ru-RU")
            : "";
        meta.textContent = `ID ${item.id.slice(0, 8)} · ${created}`;

        main.append(title, meta);

        const badge = document.createElement("span");
        badge.className = `case-badge status-${item.status}`;
        badge.textContent = CASE_STATUS_LABELS[item.status] || item.status;

        row.append(main, badge);
        list.appendChild(row);
    }
}

function describeAuditEvent(event) {
    const action = ACTION_LABELS[event.action] || event.action;
    const entity = ENTITY_LABELS[event.entity_type] || event.entity_type;
    const shortId = String(event.entity_id || "").slice(0, 8);

    let extra = "";
    if (event.action === "status_change" && event.details) {
        const oldStatus = event.details.old_status;
        const newStatus = event.details.new_status;
        if (oldStatus && newStatus) extra = `: ${oldStatus} → ${newStatus}`;
    } else if (event.action === "create" && event.details?.attributes) {
        const attrs = event.details.attributes;
        const name = attrs.title || attrs.name;
        if (name) extra = ` «${name}»`;
    } else if (event.action === "update" && event.details?.changes) {
        const fields = Object.keys(event.details.changes);
        if (fields.length) extra = ` (${fields.join(", ")})`;
    }

    return `${action}: ${entity}${extra} [${shortId}]`;
}

function renderAudit(data) {
    const counter = document.getElementById("audit-counter");
    const container = document.getElementById("activity-log-entries");
    if (!container) return;

    if (counter) {
        counter.textContent = `${data.total} ${pluralize(data.total, ["событие", "события", "событий"])}`;
    }

    container.replaceChildren();

    if (!data.items || data.items.length === 0) {
        const row = document.createElement("div");
        row.className = "log-entry";
        const dot = document.createElement("span");
        dot.className = "log-indicator";
        const message = document.createElement("span");
        message.className = "log-message";
        message.textContent = "Событий пока нет. Изменения проектов, расследований и Scope будут отображаться здесь.";
        row.append(dot, message);
        container.appendChild(row);
        return;
    }

    for (const event of data.items) {
        const row = document.createElement("div");
        row.className = "log-entry";

        const dot = document.createElement("span");
        dot.className = "log-indicator";

        const message = document.createElement("span");
        message.className = "log-message";
        message.textContent = describeAuditEvent(event);

        const time = document.createElement("span");
        time.className = "log-time";
        time.textContent = new Date(event.occurred_at).toLocaleTimeString("ru-RU");
        time.title = new Date(event.occurred_at).toLocaleString("ru-RU");

        row.append(dot, message, time);
        container.appendChild(row);
    }
}

async function refreshDashboardData() {
    try {
        const cases = await fetchJson("/api/cases?limit=5&offset=0");
        renderCases(cases);
    } catch (error) {
        console.warn("Failed to load cases:", error);
        const statCases = document.getElementById("stat-cases");
        if (statCases) statCases.textContent = "—";
    }

    try {
        const audit = await fetchJson("/api/audit?limit=6&offset=0");
        renderAudit(audit);
    } catch (error) {
        console.warn("Failed to load audit events:", error);
    }
}

// Navigation highlight (sections are placeholders until their stages).
const navigationItems = document.querySelectorAll(".nav-item");
navigationItems.forEach(item => {
    item.addEventListener("click", event => {
        event.preventDefault();
        navigationItems.forEach(nav => nav.classList.remove("active"));
        item.classList.add("active");
    });
});

const newCaseButton = document.getElementById("new-case-button");
if (newCaseButton) {
    newCaseButton.addEventListener("click", () => {
        alert(
            "Формы создания появятся при разработке UI. Сейчас создать проект, расследование и Scope можно через /docs (Swagger) или REST API."
        );
    });
}

refreshSystemStatus();
refreshDashboardData();

setInterval(() => {
    if (document.visibilityState === "visible") {
        refreshSystemStatus();
    }
}, STATUS_POLL_MS);

setInterval(() => {
    if (document.visibilityState === "visible") {
        refreshDashboardData();
    }
}, DATA_POLL_MS);
