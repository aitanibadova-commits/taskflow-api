# 📋 TaskFlow API

**A production-style REST API for team task management:** JWT auth with refresh tokens,
role-based access per project, tasks with filters / search / pagination, comments, stats,
rate limiting, PostgreSQL and Docker.

![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy_2-D71F00?logo=sqlalchemy&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Tests](https://github.com/aitanibadova-commits/taskflow-api/actions/workflows/ci.yml/badge.svg)

## Run it

```bash
git clone https://github.com/aitanibadova-commits/taskflow-api && cd taskflow-api
cp .env.example .env            # set JWT_SECRET
docker compose up --build       # API + PostgreSQL
```

Open **http://localhost:8000/docs**: interactive Swagger UI. Register, press *Authorize*, log in, try any endpoint.

Without Docker (SQLite):

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

## Endpoints

| Method | Path | Who | |
|---|---|---|---|
| `POST` | `/auth/register` | anyone | create an account |
| `POST` | `/auth/login` | anyone | OAuth2 password flow → access + refresh token |
| `POST` | `/auth/refresh` | anyone | new token pair from a refresh token |
| `POST` | `/auth/logout-all` | user | revoke every refresh token |
| `GET` | `/auth/me` | user | current user |
| `GET POST` | `/projects` | user | my projects / create (you become the owner) |
| `GET PATCH DELETE` | `/projects/{id}` | viewer / admin / owner | |
| `GET POST` | `/projects/{id}/members` | viewer / admin | list / invite by email |
| `DELETE` | `/projects/{id}/members/{user_id}` | admin, or yourself | remove / leave |
| `GET` | `/projects/{id}/stats` | viewer | counts by status & priority, overdue, completion rate |
| `GET POST` | `/projects/{id}/tasks` | viewer / member | list with filters / create |
| `GET PATCH DELETE` | `/projects/{id}/tasks/{task_id}` | viewer / member / author or admin | |
| `GET POST` | `/projects/{id}/tasks/{task_id}/comments` | viewer / member | |

### Listing tasks

```http
GET /projects/1/tasks?status=todo&status=in_progress&priority=urgent&q=login&sort=due&order=asc&limit=20&offset=0
```

| Param | |
|---|---|
| `status`, `priority` | repeatable, combined with OR |
| `mine=true` / `assignee_id` | assigned to me / to someone |
| `overdue=true` | due date passed and not done |
| `q` | case-insensitive search in title and description (`%` and `_` are escaped) |
| `sort` | `created` `updated` `due` `priority` `title`; tasks without a due date always go last |
| `limit` / `offset` | pagination, `limit` ≤ 100; the response has `total` |

```json
{
  "items": [{ "id": 12, "title": "Fix login bug", "status": "todo", "priority": "urgent", "due_date": "2026-12-20", "...": "..." }],
  "total": 37, "limit": 20, "offset": 0
}
```

## Design decisions

**Roles** — `viewer < member < admin < owner`, stored per project in `memberships`.
A single `project_access(db, project_id, user, minimum_role)` dependency guards every endpoint.
Non-members get **404, not 403**, so project ids cannot be enumerated. Admins cannot grant a role equal
to their own, and ownership can't be granted at all.

**Auth** — short-lived access tokens (15 min) and refresh tokens (14 days), both JWT/HS256 with a
`type` claim, so a refresh token is rejected as an access token. Every user has a `token_version`:
`/auth/logout-all` bumps it, and all refresh tokens issued before stop working.

**Passwords** — `hashlib.scrypt` (N=2¹⁴, r=8), stored as `scrypt$n$r$p$salt$hash` so parameters can be raised
later. Login always computes a hash, even for unknown emails, so response time does not reveal
which emails are registered, and the error message is the same in both cases.

**Rate limiting** — token bucket per IP: 120 req/min for the API and 10 req/min for `/auth/login` and
`/auth/register` against password guessing. Responses carry `X-RateLimit-*` headers and `Retry-After` on 429.

**Observability** — every response has `X-Request-ID` (taken from the request or generated) and a
`Server-Timing` header; each request is logged with method, path, status, duration and the id.

```mermaid
erDiagram
    USERS ||--o{ MEMBERSHIPS : has
    PROJECTS ||--o{ MEMBERSHIPS : has
    PROJECTS ||--o{ TASKS : contains
    TASKS ||--o{ COMMENTS : has
    USERS ||--o{ TASKS : "assigned to"
    MEMBERSHIPS {
        int user_id FK
        int project_id FK
        enum role "owner | admin | member | viewer"
    }
    TASKS {
        int id PK
        int project_id FK
        string title
        enum status "todo | in_progress | review | done"
        enum priority "low | medium | high | urgent"
        int assignee_id FK
        date due_date
    }
```

## Project structure

```
app/
  main.py          app factory, middleware, routers
  config.py        settings from environment variables
  db.py            engine, sessions (SQLite or PostgreSQL)
  models.py        SQLAlchemy 2.0 models
  schemas.py       Pydantic v2 request/response models
  security.py      scrypt hashing, JWT
  deps.py          auth and role dependencies
  ratelimit.py     token-bucket middleware
  routers/         auth, projects, tasks
tests/             29 tests: auth, permissions, filters, pagination, stats, rate limit
```

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

Every test runs against a fresh in-memory SQLite database. CI also starts the API on PostgreSQL 16 and runs an end-to-end smoke test with curl.

## License

MIT
