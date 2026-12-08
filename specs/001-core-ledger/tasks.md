# Tasks: Core Ledger — Students, Cards and Pockets

**Input**: Design documents from `specs/001-core-ledger/`
**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/api.md, quickstart.md

**Tests**: Required — constitution Principle VI (test-first for money). Test tasks come before implementation in each phase and must fail first.

## Format: `[ID] [P?] [Story] Description`

## Phase 1: Setup

- [x] T001 Add `app_env: str = "dev"` and `max_amount: int = 10_000_000` to `backend/app/config.py`; add `APP_ENV=dev` to `backend/.env.example`
- [x] T002 [P] Create packages `backend/app/models/__init__.py`, `backend/app/ledger/__init__.py`, `backend/app/services/__init__.py`, `backend/app/schemas/__init__.py`, `backend/app/api/__init__.py`
- [x] T003 Create test harness `backend/tests/conftest.py`: create/drop `kadi_test` DB via admin connection, set `DATABASE_URL` before importing app, run `alembic upgrade head` programmatically, per-test cleanup with `session_replication_role = replica` + TRUNCATE + re-seed system accounts, fixtures `db` (Session) and `client` (TestClient)

## Phase 2: Foundational (blocks all stories)

- [x] T004 Create models in `backend/app/models/` (school.py, people.py, card.py, ledger.py) per data-model.md: schools (`name` unique, 1–200 chars), guardians (`phone` unique `+255[67]\d{8}`), students, student_guardians, cards (`status` CHECK IN ('ACTIVE','BLOCKED','REPLACED'), partial unique `(student_id) WHERE status='ACTIVE'`), accounts (`kind` CHECK IN the five kinds; student_id required iff STUDENT_*; unique `(student_id, kind)`; partial unique `(kind) WHERE student_id IS NULL`), journal_entries (`idempotency_key` unique 1–100 chars, `request_hash`, `reverses_entry_id` unique nullable), postings (BIGINT `amount` CHECK `<> 0`); export all in `models/__init__.py`
- [x] T005 Write migration `backend/migrations/versions/0001_core_ledger.py`: tables, indexes, deferred constraint trigger `postings_balanced` (sum 0, count ≥ 2), triggers forbidding UPDATE/DELETE/TRUNCATE on journal_entries and postings ("ledger is append-only"), seed TOPUP_CLEARING, MERCHANT_PAYABLE, OPERATOR_PAYABLE
- [x] T006 [P] Create errors `backend/app/ledger/errors.py` (DomainError with `code` + HTTP status per contracts/api.md) and register exception handler in `backend/app/main.py`
- [x] T007 [P] Write `backend/tests/test_ledger_db_guards.py`: raw-SQL unbalanced entry fails at commit, single-line entry fails, UPDATE/DELETE on postings and journal_entries fails, amount 0 rejected

## Phase 3: User Story 1 — Enrol a student with two pockets (P1) 🎯 MVP

**Goal**: school, guardian, student with MEALS + TRANSIT at 0.
**Independent Test**: create school, guardian, student → balances 0/0.

- [x] T008 [P] [US1] Write `backend/tests/test_enrolment.py`: enrol creates exactly 2 pockets at 0; missing name/school/guardian → 422; phone normalisation (`0712345678` → `+255712345678`, invalid → 422); duplicate phone/school name → 409
- [x] T009 [P] [US1] Pydantic schemas in `backend/app/schemas/people.py` (SchoolIn/Out, GuardianIn/Out with phone normaliser, StudentIn/Summary/Detail, Balances)
- [x] T010 [US1] Enrolment service in `backend/app/services/enrolment.py` (create school, guardian, student + both pockets in one transaction)
- [x] T011 [US1] Routers `backend/app/api/schools.py`, `backend/app/api/guardians.py`, `backend/app/api/students.py` (POST/GET per contract, GET student detail with balances); include in `backend/app/main.py`

## Phase 4: User Story 2 — Money moves safely through the ledger (P1)

**Goal**: balanced, idempotent, reversible, never-negative postings.
**Independent Test**: dev credit 10,000, replay, conflicting replay, reverse.

- [x] T012 [P] [US2] Write `backend/tests/test_ledger_service.py`: balanced post ok; unbalanced/one-line/zero/non-int/above max_amount rejected; pocket negative rejected; replay same key returns same entry with no new postings; same key different payload → IDEMPOTENCY_CONFLICT; reversal restores balance; double reversal → ALREADY_REVERSED; reversing a REVERSAL → NOT_REVERSIBLE; reversal that would make pocket negative rejected; trial balance sums to 0
- [x] T013 [P] [US2] Write `backend/tests/test_concurrency.py`: 50 threads each debit 1,000 from a pocket holding 20,000 (via transfer) → exactly 20 succeed, final balance 0
- [x] T014 [US2] Implement `backend/app/ledger/service.py`: `post_entry(session, *, key, entry_type, description, postings, request_payload)` (hash canonical JSON, check existing key, lock accounts `ORDER BY id FOR UPDATE`, check student pockets non-negative, insert, handle unique-violation race), `reverse_entry`, `get_balance(s)`, `trial_balance`
- [x] T015 [US2] Ledger schemas in `backend/app/schemas/ledger.py` (Entry, PostingOut, ReverseIn, DevCreditIn, TrialBalance)
- [x] T016 [US2] Routers `backend/app/api/ledger.py` (GET entry, POST reverse, GET trial-balance; `Idempotency-Key` header required) and `backend/app/api/dev.py` (POST /dev/credit, 404 unless `app_env == "dev"`); 201 first / 200 replay
- [x] T017 [US2] API tests in `backend/tests/test_api_ledger.py`: dev credit + replay via HTTP, missing header 422, dev endpoint 404 when app_env != dev

## Phase 5: User Story 3 — Issue, block and replace a card (P2)

**Goal**: card lifecycle with one active card per student.
**Independent Test**: issue, duplicate rejected, block/unblock, replace keeps balance.

- [x] T018 [P] [US3] Write `backend/tests/test_cards.py`: issue; UID normalised (`04:a2:3b:1c` → `04A23B1C`); UID taken → 409; second active → 409; block/unblock; unblock refused if other active; replace → old REPLACED, new ACTIVE, balances unchanged; REPLACED cannot be blocked/unblocked/replaced; lookup by UID
- [x] T019 [P] [US3] Card schemas in `backend/app/schemas/cards.py`
- [x] T020 [US3] Card service `backend/app/services/cards.py` (issue, block, unblock, replace, lookup; map integrity errors to codes)
- [x] T021 [US3] Router `backend/app/api/cards.py` per contract; include in main

## Phase 6: User Story 4 — Guardian-authorised pocket transfer (P2)

- [x] T022 [P] [US4] Write `backend/tests/test_transfers.py`: 2,000 Meals→Transit ok; insufficient funds 409; `guardian_authorised=false` → 403; guardian not linked to student → 403; same pocket / amount ≤ 0 → 422; replay idempotent
- [x] T023 [US4] `transfer_between_pockets` in `backend/app/ledger/service.py` and `POST /ledger/transfers` in `backend/app/api/ledger.py`

## Phase 7: User Story 5 — Balances and statement (P3)

- [x] T024 [P] [US5] Write `backend/tests/test_statement.py`: 30 entries → page 1 has 20 newest, page 2 has 10; `balance_after` correct; date filter uses Africa/Dar_es_Salaam; page_size > 100 → 422
- [x] T025 [US5] `statement()` in `backend/app/ledger/service.py` (window SUM for balance_after) and `GET /students/{id}/statement`, `GET /students/{id}/balances` in `backend/app/api/students.py`

## Phase 8: Frontend admin (US1–US5)

- [x] T026 [P] Create `frontend/src/lib/api.ts` (typed fetch, base `NEXT_PUBLIC_API_URL`, throws ApiError with code/detail, `idempotencyKey()` via `crypto.randomUUID()`), `frontend/src/lib/i18n.ts` (en/sw dictionary), `frontend/src/lib/format.ts` (TZS formatting, Dar es Salaam time)
- [x] T027 [US1] `frontend/src/app/admin/layout.tsx` and `frontend/src/app/admin/students/page.tsx`: list students with balances; forms to create school, guardian, student
- [x] T028 [US2] [US3] [US4] [US5] `frontend/src/app/admin/students/[id]/page.tsx`: balances, guardians, cards (issue/block/unblock/replace), transfer form, dev credit form, statement per pocket with paging and date filter, reverse button per line
- [x] T029 Link `/admin/students` from `frontend/src/app/page.tsx`

## Phase 9: Polish

- [x] T030 Run `uv run pytest`, `uv run ruff check .`, `npm run lint`; fix failures
- [x] T031 DART/BRT grep check over specs, backend/app, frontend/src
- [x] T032 Update `README.md` (phase 1 status, admin URL, test DB note) and walk through quickstart.md demo

## Dependencies

- Setup → Foundational → US1 → US2 → (US3, US4, US5 in any order) → Frontend → Polish.
- US2 needs US1 (students/pockets). US4 needs US2 service. US5 needs US2 postings.

## Parallel examples

- Phase 2: T006 and T007 together after T004/T005.
- US1: T008 and T009 together.
- US3: T018 and T019 together; US3 can proceed in parallel with US4/US5 after US2.

## Implementation strategy

MVP = Phases 1–4 (enrol + safe ledger, provable by tests). Then cards, transfers, statement, frontend. Stop after Phase 9 for owner review and commit.
