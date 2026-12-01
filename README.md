# Warehouse Management System — API

Django REST Framework API for a 5×5 warehouse (A1 = transfer point, 24 storage locations).
The UI, design notes and test results live in the UI repository:
**https://github.com/prakhar23381/wms-ui** (see its `README.md`, `DESIGN.md`, `AI_USAGE.md`).

## Runtime

- **Python 3.12** (tested with 3.12.3 locally, 3.12.7 on Render)
- Django 6.1, DRF 3.18 — exact versions pinned in `requirements.txt`

## Local setup (SQLite)

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

export SQLITE_PATH=$PWD/db.sqlite3          # database file (default ./db.sqlite3)
export EVAL_ADMIN_USERNAME=demo_admin       EVAL_ADMIN_PASSWORD='<local-password-12+>'
export EVAL_AUDITOR_USERNAME=demo_auditor   EVAL_AUDITOR_PASSWORD='<local-password-12+>'
export EVAL_TECHNICIAN_USERNAME=demo_technician EVAL_TECHNICIAN_PASSWORD='<local-password-12+>'

python manage.py migrate --noinput          # also creates the 25 grid locations
python manage.py seed_demo                  # demo users, shuttle, reproducible history
python manage.py runserver 127.0.0.1:8000 --noreload
```

Readiness: `GET /health/` → `{"status":"ok","db":"ok"}` (no authentication).

## Management commands

| Command | Effect | Safe to repeat? |
|---|---|---|
| `seed_demo` | Creates/updates the three demo accounts from `EVAL_*` (password + role + active reset), ensures grid + shuttle `SH-01`, and seeds ~10 days of pallet history **only if the database has no pallets** (fixed RNG seed 42, dates relative to today). `--skip-users` skips accounts. | Yes — never duplicates accounts, never deletes data. |
| `reset_demo --yes` | **Destructive.** Deletes all pallets/movements, then runs `seed_demo`. Refuses unless the DB is SQLite **and** `SQLITE_PATH` is explicitly set. User accounts are kept. | Only on an evaluation DB. |

`evaluation.json` runs `python manage.py seed_demo` after migrations and uses `/health/` as the ready path.

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `SQLITE_PATH` | `./db.sqlite3` | SQLite file (local/evaluation) |
| `DATABASE_URL` | — | Postgres URL; when set it is used instead of SQLite (hosted) |
| `DJANGO_DEBUG` | `1` | `0` in production |
| `DJANGO_SECRET_KEY` | dev key when DEBUG | **Required** when `DJANGO_DEBUG=0` |
| `DJANGO_ALLOWED_HOSTS` | `127.0.0.1,localhost` | Comma list (Render hostname is added automatically) |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | UI origin(s). With DEBUG on, any `localhost`/`127.0.0.1` port is also allowed |
| `LOGIN_THROTTLE_RATE` | `60/min` | Login attempts per client IP |
| `WAREHOUSE_TIME_ZONE` | `Asia/Kolkata` | Defines "end of day" for occupancy history |
| `EVAL_*_USERNAME` / `EVAL_*_PASSWORD` | — | Demo accounts for `seed_demo` (ADMIN, AUDITOR, TECHNICIAN) |

See `.env.example` (placeholders only).

## Local vs hosted

| | Local evaluation | Hosted (Render free + Neon free) |
|---|---|---|
| Database | SQLite at `SQLITE_PATH` | Neon Postgres via `DATABASE_URL` (durable; Render disk is ephemeral) |
| DEBUG | on (localhost CORS regex) | off, HTTPS proxy header, secure cookies |
| Server | `runserver` | `gunicorn` (`render.yaml`, `build.sh` runs migrate + seed on every deploy) |
| Cold start | none | Free instance sleeps after ~15 min idle; first request can take ~50 s |

Behaviour is otherwise identical; partial unique constraints work on both SQLite and Postgres.

## API overview

All endpoints under `/api/` require `Authorization: Token <key>` except login. Errors are always
`{"detail": str, "code": str, "field_errors": {field: [str]}}`.

| Method & path | Roles |
|---|---|
| `POST /api/auth/login/`, `POST /api/auth/logout/`, `GET /api/auth/me/` | public / any |
| `GET /api/locations/`, `GET /api/pallets/[?status=IN_STOCK]`, `GET /api/pallets/<id>/`, `GET /api/shuttle/` | any role |
| `POST /api/operations/load/`, `POST /api/operations/unload/` | technician, admin |
| `GET /api/dashboard/` | auditor, admin |
| `GET/POST /api/users/`, `PATCH /api/users/<id>/`, `POST /api/users/<id>/set-password/` | admin |
