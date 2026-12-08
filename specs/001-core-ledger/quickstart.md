# Quickstart: 001-core-ledger

## Prerequisites
Docker Desktop running; `uv`; Node 20+.

## Run
```powershell
docker compose up -d db
cd backend
uv run alembic upgrade head
uv run pytest            # all green; creates/uses kadi_test DB
uv run ruff check .
uv run uvicorn app.main:app --reload --port 8010
```
```powershell
cd frontend
npm run lint
npm run dev              # http://localhost:3000/admin/students
```

## Demo flow (UI)
1. Create a school, a guardian (phone `0712345678` → stored `+255712345678`), and a student.
2. Student shows Meals 0 / Transit 0.
3. Issue card `04:A2:3B:1C` → stored `04A23B1C`, ACTIVE. Issuing a second card → error.
4. Dev credit 10,000 to Meals → Meals 10,000.
5. Transfer 2,000 Meals→Transit (guardian authorised) → 8,000 / 2,000.
6. Transfer 50,000 → "Insufficient funds", balances unchanged.
7. Reverse the dev credit → refused (would make Meals negative: 8,000 − 10,000).
8. Replace card with `04A23B1D` → old REPLACED, new ACTIVE, balances unchanged.
9. Statement for Meals lists credit and transfer with balance after each line.

## Invariant checks
- `GET /ledger/trial-balance` → `accounts_total` = 0.
- psql: `UPDATE postings SET amount = 1;` → error "ledger is append-only".
- Replay step 4 with the same Idempotency-Key → same entry id, `replayed: true`.
- `grep -riE "\bdart\b|\bbrt\b" specs backend/app frontend/src` → no matches.
