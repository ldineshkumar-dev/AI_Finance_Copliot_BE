# PharmaFin AI Copilot — Backend

FastAPI backend for the PharmaFin AI Copilot finance operations platform. See `CLAUDE.md` for
architecture, data model, and API surface. This README covers local setup for the current
foundation increment (auth, users, branches, vendors, approvals, audit — see `CLAUDE.md` for
what's deferred to later milestones).

## Prerequisites

- Python 3.12+
- A reachable Postgres database (this project targets a cloud-hosted Supabase Postgres
  instance — Supabase Auth and Storage are **not** used, only the Postgres connection string)
- Redis (local via Docker, or any reachable instance)
- Docker + Docker Compose (optional, for running everything in containers)

## Setup

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install -r requirements-dev.txt   # includes requirements.txt

cp .env.example .env
# edit .env: set DATABASE_URL (and TEST_DATABASE_URL) to your Supabase Postgres connection
# string, and set JWT_SECRET to a real random value.

alembic upgrade head              # applies all migrations (branches/roles reference data is
                                   # seeded by the migration itself)
python scripts/seed.py            # adds demo user accounts (one per role) + demo vendors
```

Migrations are managed with Alembic (`migrations/` holds `env.py` + `versions/`, `alembic.ini` is
at the repo root). Common commands:

```bash
alembic upgrade head                              # apply all pending migrations
alembic downgrade -1                               # roll back one revision
alembic revision --autogenerate -m "add X table"   # generate a new revision from model changes
                                                    # -- always read the generated file: autogenerate
                                                    # cannot detect triggers, RLS policies, or
                                                    # CHECK constraint changes on existing columns
alembic history                                    # show the revision graph
```

## Running

**Locally (two processes + Redis):**

```bash
# terminal 1
uvicorn app.main:app --reload

# terminal 2
arq app.workers.worker.WorkerSettings

# terminal 3 (if you don't have Redis running already)
redis-server
```

**Via Docker Compose** (runs `api`, `worker`, `redis`, `qdrant` — Postgres stays external/cloud):

```bash
docker compose up --build
```

The API is served at `http://localhost:8000`, with interactive docs at `/docs`.

## Seeded users

`scripts/seed.py` creates one user per role (email `<role>@pharmafin.dev`, password printed by
the script on first run) so every role can be exercised via `POST /api/v1/auth/login`.

## Tests

```bash
pytest
```

`pytest` is self-sufficient given just a reachable `TEST_DATABASE_URL` (empty or already
migrated): a session-scoped fixture runs `alembic upgrade head` (via Alembic's Python API,
pointed at `TEST_DATABASE_URL` through the `ALEMBIC_DATABASE_URL` override) and the demo seed
data automatically before the first test runs. Each test then gets its own SAVEPOINT-backed
session that is rolled back at teardown, so tests never see each other's writes and leave no
data behind — but never point `TEST_DATABASE_URL` at a database holding real data regardless.

Requires a real Postgres (no sqlite fallback — the schema uses Postgres-only features: RLS,
`pg_trgm`, `gen_random_uuid()`, JSONB). A quick disposable one for local test runs:

```bash
docker run -d --name pharmafin-test-pg -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=pharmafin_test -p 55432:5432 postgres:16-alpine
export TEST_DATABASE_URL="postgresql://postgres:postgres@localhost:55432/pharmafin_test?sslmode=disable"
```

## Project layout

See `CLAUDE.md` for the full architecture write-up. In short: `app/core/` holds cross-cutting
infrastructure (config, DB engine + shared base model, security, RBAC/scope dependencies, error
handling, logging); `app/components/<feature>/` holds each domain feature as a self-contained
package of `models.py` + `schema.py` + `service.py` + `router.py`; `app/workers/` holds the ARQ
background-job worker.
