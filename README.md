# Kadi Moja

One NFC card or wristband per student for **school canteen meals** and **daladala fares** in Dar es Salaam,
topped up by parents and sponsors with mobile money (ClickPesa: M-Pesa, Mixx by Yas, Airtel Money, HaloPesa).

Built in small phases with [spec-kit](https://github.com/github/spec-kit). Project principles: `.specify/memory/constitution.md`.
Feature specs: `specs/NNN-name/`.

## Layout

| Path | What |
| --- | --- |
| `backend/` | FastAPI, SQLAlchemy 2, Alembic, pytest (managed with uv) |
| `frontend/` | Next.js App Router + Tailwind (portals and PWA terminals) |
| `docker-compose.yml` | PostgreSQL 17 on host port **5433** |

## Run locally

```powershell
docker compose up -d db

cd backend
copy .env.example .env      # first time only
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8010   # http://localhost:8010/health

cd ..\frontend
copy .env.example .env.local   # first time only
npm install
npm run dev                    # http://localhost:3000  (school admin: /admin/students)
```

After pulling new migrations, restart the API so it serves the new routes.

Ports 5433 and 8010 are used because 5432 and 8000 are often taken by other local projects.

## Tests

```powershell
cd backend;  uv run pytest; uv run ruff check .
cd frontend; npm run lint
```

Backend tests run against a real PostgreSQL database `kadi_test` on the same server (port 5433).
The suite drops and recreates it on each run, because the ledger's guarantees live partly in
database triggers and constraints.

## Phases

0. Bootstrap ✅
1. `001-core-ledger` ✅: students, cards, Meals/Transit pockets, double-entry ledger
   (demo: `specs/001-core-ledger/quickstart.md`)
2. `002-topups-clickpesa`: mobile money top-ups, guardian portal
3. `003-canteen-pos`: canteen terminal (PWA, Web NFC)
4. `004-daladala-fares`: routes, stages, student fares, conductor terminal
5. `005-offline-sync`: offline queue and idempotent sync
6. `006-ussd-notifications`: USSD menu and SMS receipts
7. `007-reporting-settlement`: dashboards, reconciliation, payouts
