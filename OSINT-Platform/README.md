# OSINT Platform

Локальная модульная платформа для проведения OSINT-расследований с собственным ядром (Core Engine), независимым слоем коннекторов (Connector Layer) и единой моделью данных.

**Текущее состояние:** Этап 1 — фундамент (`Project` → `Case` → `Scope`), мягкое удаление и восстановление, журнал аудита, строгая валидация и проверка Scope с объяснением причин отказа, мониторинг состояния Backend / PostgreSQL / Redis / ресурсов, базовый дашборд на ванильном HTML/CSS/JS.

## Ключевые принципы (действуют уже сейчас)

- **Локальный режим:** по умолчанию всё слушает только `127.0.0.1`. Один локальный пользователь Windows (`actor = local_user`), без многопользовательской авторизации.
- **Никакого автономного сбора:** любые операции сбора запускаются только по явному действию пользователя (Job Engine — Этап 3).
- **Soft delete по умолчанию:** `DELETE` переводит запись в `deleted_at`, не стирая её физически. Восстановление — через `POST .../restore`. Физического удаления через API сейчас нет.
- **Аудит в одной транзакции:** создание, изменение, смена статуса Scope, мягкое удаление и восстановление записываются в `audit_events` атомарно с самим изменением.
- **Не ломаем существующие данные:** миграции только добавляются через Alembic; старые миграции не переписываются. Поля `allowed_targets`, `excluded_targets`, `allowed_tools`, `restrictions` сохранены в `JSONB`; старые записи со свободной структурой продолжают читаться (при проверке Scope такие правила дают явное предупреждение `invalid_scope_rule`, а не падают).
- **Scope не сдерживает движок искусственно:** пустые `allowed_targets` / `allowed_tools` означают «без ограничений». Технические лимиты (CPU, RAM, параллельность, rate limits, таймауты) будут в Resource Manager (Этап 4).

---

## Запуск на Windows (venv)

### Требования

- Python 3.11+
- PostgreSQL 17 и Redis 7 — либо через **Docker Desktop** (`docker-compose.yml`), либо как локальные службы Windows.

### 1. Подготовка окружения (PowerShell, из папки `OSINT-Platform`)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
copy .env.example .env
```

Открой `.env` и задай свой `POSTGRES_PASSWORD` (и такой же пароль в `DATABASE_URL`).

### 2. Запуск PostgreSQL и Redis

Вариант А — Docker Desktop:

```powershell
docker compose up -d
```

Вариант Б — локально установленные PostgreSQL/Redis: создай БД и пользователя из `.env` (`osint_db` / `osint_user`) и убедись, что они доступны на `127.0.0.1:5432` и `127.0.0.1:6379`.

### 3. Миграции БД

```powershell
alembic upgrade head
```

### 4. Запуск Backend + Web UI

```powershell
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000 --reload
```

- Дашборд: http://127.0.0.1:8000/
- Swagger UI: http://127.0.0.1:8000/docs

### 5. Диагностика подключений

Во втором терминале (с активированным `venv`):

```powershell
python scripts/check_connections.py
```

Скрипт проверяет OpenAPI, `/api/health` (PostgreSQL + Redis с задержкой в мс), `/api/system/status`, чтение проектов/расследований/Scope и целостность связей. Адрес можно переопределить переменной `OSINT_BASE_URL`.

---

## API Этапа 1

Все списки используют единый формат `{ "items": [...], "total": N, "limit": L, "offset": O }` и поддерживают `limit`, `offset` и `deleted=exclude|only|all` (по умолчанию `exclude`).

### Система и аудит

| Метод и путь | Назначение |
|---|---|
| `GET /api/health` | `200 ok`, если БД и Redis доступны; `503 degraded` с разбором по компонентам (`postgres`, `redis`, `latency_ms`, безопасное `error` без паролей), если что-то недоступно |
| `GET /api/system/status` | Статус `backend`, `postgres`, `redis`, `workers` (`not_configured` до Этапа 3) + CPU / RAM / диск |
| `GET /api/audit` | Журнал аудита; фильтры `entity_type`, `entity_id`, `project_id`, `case_id`, `action` |

### Проекты, расследования, Scope

| Ресурс | Операции |
|---|---|
| `/api/projects/` (`/api/projects`) | `GET`, `POST`; `GET/PUT/PATCH/DELETE /api/projects/{id}`; `POST /api/projects/{id}/restore` |
| `/api/cases` | `GET` (фильтры `project_id`, `status`, `search`), `POST`; `GET/PUT/PATCH/DELETE /api/cases/{id}`; `POST /api/cases/{id}/restore` |
| `/api/cases/{case_id}/scopes` | `GET`, `POST` |
| `/api/scopes/{id}` | `GET`, `PUT`, `PATCH`, `DELETE`, `POST /api/scopes/{id}/restore` |
| `/api/scopes/{id}/status` | `PATCH` — смена статуса `{"status": "active"}` |
| `/api/scopes/{id}/check` | `POST` — «сухая» проверка запуска без старта сбора |

Правила удаления и восстановления:

- Проект с активными (не удалёнными) расследованиями удалить нельзя: `409`, код `project_has_active_cases` и количество дел в `context.active_cases`.
- Мягкое удаление расследования скрывает его Scope. При восстановлении расследования Scope снова видны, кроме тех, что были удалены индивидуально раньше.
- Восстановить потомка, пока удалён родитель, нельзя (`409` с объяснением, кого восстановить первым).

Ошибки доменной логики возвращаются как:

```json
{
  "detail": "Человекочитаемое объяснение причины",
  "code": "machine_readable_code",
  "context": {}
}
```

### Формат целей Scope

`type`: `domain` | `ip` | `cidr` | `url` | `email` | `asn`.

```json
{
  "type": "domain",
  "value": "example.com",
  "include_subdomains": true,
  "note": "Основной домен"
}
```

Нормализация на входе:

- `domain`: lowercase, IDNA (punycode), убирается завершающая точка; `*.example.com` эквивалентно `example.com` с `include_subdomains=true` (по умолчанию для домена `true`). Для остальных типов `include_subdomains` запрещён.
- `ip` / `cidr`: канонический вид через `ipaddress` (IPv4/IPv6). У CIDR с ненулевыми битами хоста (`192.168.1.5/24`) ошибка подскажет правильную сеть `192.168.1.0/24`.
- `url`: только `http`/`https`, без логина/пароля; lowercase хоста, удаление дефолтного порта (`:80`/`:443`) и `#fragment`, пустой путь → `/`.
- `email`: lowercase + проверка локальной части и домена.
- `asn`: `13335` и `as13335` → `AS13335`.

Правила сопоставления:

- `excluded_targets` проверяются **первыми** и всегда имеют приоритет над `allowed_targets`.
- Правило `domain` покрывает сам домен, поддомены (если `include_subdomains=true`) и URL на этом хосте (граница меток строгая: `badexample.com` не совпадает с `example.com`).
- Правило `cidr` в `allowed_targets` разрешает IP внутри сети и только подсети, целиком входящие в неё; в `excluded_targets` — запрещает при любом пересечении диапазонов.
- `allowed_tools` сравниваются без учёта регистра; пустой список = любые инструменты.

### Жизненный цикл Scope

```
draft ──► active ◄──► paused
  │         │           │
  └─────────┴───────────┴──► archived (конечный статус, только чтение)
```

- `expired` вычисляется автоматически по `expires_at` и отображается в поле `effective_status` (само хранимое `status` при чтении не перезаписывается). Активировать Scope с прошедшим `expires_at` нельзя — сначала продли `expires_at`.
- Если `starts_at` в будущем, активный Scope до наступления `starts_at` вернёт отказ `scope_not_started` с датой начала.

Пример «сухой» проверки:

```powershell
curl -X POST http://127.0.0.1:8000/api/scopes/<scope_id>/check `
  -H "Content-Type: application/json" `
  -d '{"tool_name": "amass", "target": {"type": "domain", "value": "sub.example.com"}}'
```

Ответ всегда `200` для существующего Scope и содержит `allowed`, `effective_status`, полный список `reasons` (`code` + `message`) и `warnings`.

---

## Тесты

```powershell
pip install -r requirements-dev.txt
pytest
```

- Юнит-тесты нормализации целей и Scope не требуют БД.
- Интеграционные тесты используют временный PostgreSQL:
  - **Windows:** создай отдельную пустую тестовую БД (например `osint_test_db` — **она очищается `TRUNCATE` между тестами!**) и задай перед запуском:
    ```powershell
    $env:TEST_DATABASE_URL="postgresql+psycopg://osint_user:osint_password@127.0.0.1:5432/osint_test_db"
    pytest
    ```
  - **Linux/macOS:** при установленном `pgserver` временный PostgreSQL поднимается автоматически, если `TEST_DATABASE_URL` не задан.
- Проверить, что модели SQLAlchemy и миграции не разошлись: `alembic check` (при запущенной и мигрированной БД).

## Структура `backend/`

- `core/` — доменная логика ядра без привязки к FastAPI/БД (`targets.py`, `scope_management.py`).
- `services/` — транзакционные операции, soft delete/restore, аудит, health/resource probes.
- `api/` — тонкие HTTP-роутеры FastAPI.
- `models/`, `schemas/` — SQLAlchemy-модели и Pydantic-схемы.
- `connectors/`, `workers/` — заготовки под Этапы 3–6.
