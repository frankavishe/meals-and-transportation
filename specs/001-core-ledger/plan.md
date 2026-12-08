# Implementation Plan: Core Ledger — Students, Cards and Pockets

**Branch**: `001-core-ledger` | **Date**: 2026-12-08 | **Spec**: [spec.md](spec.md)
**Input**: Feature specification from `specs/001-core-ledger/spec.md`

## Summary

Add schools, guardians, students (with MEALS + TRANSIT pockets), NFC cards and an append-only
double-entry ledger in integer TZS. Integrity is enforced twice: in a Python ledger service
(balance check, non-negative pockets, idempotency with request hash, row locks in account-id
order) and in PostgreSQL (deferred constraint trigger for zero-sum entries, triggers that
forbid UPDATE/DELETE, CHECK constraints). A small Next.js admin area exercises it.

## Technical Context

**Language/Version**: Python 3.13 (backend), TypeScript / Next.js 16 App Router (frontend)
**Primary Dependencies**: FastAPI, SQLAlchemy 2.x, Alembic, Pydantic v2, psycopg 3; Tailwind
**Storage**: PostgreSQL 17 (Docker, host port 5433); test DB `kadi_test` on the same server
**Testing**: pytest + FastAPI TestClient against real Postgres; eslint for frontend
**Target Platform**: Local dev on Windows; Linux server later
**Project Type**: Web application (backend API + frontend)
**Performance Goals**: Balance + first statement page < 2 s for 1,000 movements (SC-006)
**Constraints**: Integer TZS only; append-only ledger; no auth this phase; dev credit only when `APP_ENV=dev`
**Scale/Scope**: Hundreds of students per school, a few schools in pilot

## Constitution Check

| Principle | Status | How |
| --- | --- | --- |
| I. Daladala-only | PASS | Only `OPERATOR_PAYABLE` system account; no DART/BRT anywhere; grep check in quickstart |
| II. Ledger integrity | PASS | BIGINT amounts, zero-sum enforced in service + deferred DB trigger, append-only triggers, reversals, non-negative pockets with `FOR UPDATE`, idempotency key + request hash |
| III. Pocket separation | PASS | Postings target a specific pocket account; only `POCKET_TRANSFER` crosses pockets and requires `guardian_authorised=true` + guardian linked to student |
| IV. Offline-first | N/A this phase | Ledger API is idempotent by key, which the Phase 5 sync will rely on |
| V. Security & privacy | PASS (scoped) | Minimal student PII (name, class); no secrets in source; auth deferred to Phase 2/7 per spec assumptions; dev credit disabled outside dev |
| VI. Test-first | PASS | Tests for ledger invariants written before service code (tasks order) |
| VII. Small phases | PASS | One feature, no new external providers |

Post-design re-check: PASS (no new violations).

## Project Structure

### Documentation (this feature)

```text
specs/001-core-ledger/
├── plan.md  research.md  data-model.md  quickstart.md
├── contracts/api.md
└── checklists/requirements.md
```

### Source Code

```text
backend/
├── app/
│   ├── config.py            # + app_env, max_amount
│   ├── db.py                # Base, session (existing)
│   ├── main.py              # include routers, error handlers
│   ├── models/              # school.py, people.py (guardian, student, link), card.py, ledger.py
│   ├── ledger/
│   │   ├── errors.py        # LedgerError subclasses → HTTP codes
│   │   └── service.py       # post_entry, reverse_entry, transfer_between_pockets, balances, statement
│   ├── services/            # enrolment.py (student + pockets), cards.py
│   ├── schemas/             # Pydantic request/response models
│   └── api/                 # schools.py, guardians.py, students.py, cards.py, ledger.py, dev.py
├── migrations/versions/0001_core_ledger.py   # tables + triggers + seed system accounts
└── tests/
    ├── conftest.py          # creates kadi_test, alembic upgrade, per-test cleanup
    ├── test_ledger_db_guards.py
    ├── test_ledger_service.py
    ├── test_concurrency.py
    ├── test_cards.py
    └── test_api.py

frontend/src/
├── lib/api.ts  lib/i18n.ts  lib/format.ts
└── app/admin/
    ├── layout.tsx
    └── students/
        ├── page.tsx               # list + create (school, guardian, student)
        └── [id]/page.tsx          # balances, cards, transfer, dev credit, statement
```

**Structure Decision**: Existing `backend/` + `frontend/` web-app layout from Milestone 0.

## Complexity Tracking

No constitution violations to justify.
