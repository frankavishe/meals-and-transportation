# Tasks: Mobile-Money Top-ups and Guardian Portal

**Input**: Design documents from `specs/002-topups-clickpesa/`
**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/api.md, quickstart.md

**Tests**: Required by constitution Principle VI (test-first for money). Test tasks come before implementation in each phase and must fail first.

## Format: `[ID] [P?] [Story] Description`

## Phase 1: Setup

- [x] T001 Add `pyjwt` to `backend/pyproject.toml` dependencies (`uv add pyjwt`)
- [x] T002 Add settings to `backend/app/config.py`:
  - `auth_secret` (dev placeholder)
  - `topup_min=1000`, `topup_max=500000`, `topup_pending_timeout_min=30`
  - `otp_ttl_min=5`, `otp_max_attempts=5`, `otp_max_requests=3`, `otp_window_min=10`
  - `session_ttl_hours=12`
  - `clickpesa_base_url="https://api.clickpesa.com"`, `clickpesa_client_id=""`, `clickpesa_api_key=""`, `clickpesa_checksum_key=""`

  Document `AUTH_SECRET` and the `CLICKPESA_*` settings in `backend/.env.example`.
- [x] T003 [P] Add error codes to `backend/app/ledger/errors.py`: `UNAUTHENTICATED` 401, `OTP_INVALID` 401, `OTP_RATE_LIMITED` 429, `TOPUP_LIMIT` 422, `BAD_SIGNATURE` 401, `PROVIDER_ERROR` 502, `PROVIDER_MISMATCH` 409.

## Phase 2: Foundational (blocks all stories)

- [x] T004 Add `TOPUP = "TOPUP"` to `ENTRY_TYPES` and the CHECK in `backend/app/models/ledger.py`.
- [x] T005 Create `backend/app/models/topup.py` with `TopUp` and `GuardianOtp`, columns per data-model.md, and export both from `models/__init__.py`. `TopUp` constraints:
  - `status` CHECK IN ('PENDING','SUCCEEDED','FAILED','EXPIRED')
  - `pocket` CHECK IN ('MEALS','TRANSIT')
  - `amount > 0`
  - `order_reference` matches `^[A-Z0-9]{1,20}$` and is unique
  - `idempotency_key` unique
  - `journal_entry_id` unique
  - `ck_topups_entry_iff_succeeded`
- [x] T006 Write migration `backend/migrations/versions/0002_topups.py`. It replaces `ck_journal_entries_type` to add 'TOPUP', creates `topups` and `guardian_otps` with their indexes, and includes a downgrade.
- [x] T007 Add `topups, guardian_otps` to the TRUNCATE list in `backend/tests/conftest.py`.
- [x] T008 Write `backend/tests/test_ledger_commit_flag.py` (test first). `post_entry(commit=False)` flushes without committing, so a rollback discards the entry. The default still commits.
- [x] T009 Add a `commit: bool = True` keyword to `post_entry` in `backend/app/ledger/service.py`. When false it flushes instead of committing, and error handling is unchanged.
- [x] T010 [P] Write `backend/tests/test_checksum.py` (test first) covering:
  - key order independence at every nesting level
  - compact separators
  - non-ASCII characters left unescaped
  - `checksum` and `checksumMethod` excluded
  - a pinned vector computed by hand with `hmac`
  - tampering with any field fails verification
- [x] T011 [P] Implement `backend/app/payments/checksum.py` with `canonical_json(obj)`, `compute_checksum(payload, key)` and `verify_checksum(payload, key) -> bool`, using `hmac.compare_digest`.
- [x] T012 Create `backend/app/payments/base.py` with:
  - `ProviderStatus` (SUCCEEDED, FAILED or PENDING, plus `IGNORED` for ON-HOLD, REFUNDED and REVERSED)
  - `ProviderResult` (status, provider_reference, amount: int | None, message, raw_status)
  - `WebhookEvent` (order_reference, result)
  - `ProviderError`
  - a `PaymentProvider` Protocol with `name`, `initiate(order_reference, amount, phone_255) -> ProviderResult`, `query(order_reference) -> ProviderResult` and `parse_webhook(body: dict) -> WebhookEvent | None`, which raises `BadSignature` if the checksum is invalid and returns None for events that are not about payments
  - `map_status()` per research R1
- [x] T013 [P] Write `backend/tests/test_clickpesa_client.py` (test first) using `httpx.MockTransport`. It covers:
  - the token is fetched with `client-id` and `api-key` headers and cached across calls
  - a 401 triggers one token refresh and a retry
  - initiate sends `amount` as a string, `currency` "TZS", `orderReference`, `phoneNumber` "2557…" and a valid `checksum`
  - initiate maps PROCESSING to PENDING and FAILED to FAILED
  - query reads the first element of the array, and SETTLED maps to SUCCEEDED
  - query on a 404 raises `ProviderError`
  - a webhook with a bad or missing checksum raises `BadSignature`
  - a webhook without a checksum key configured raises `BadSignature`
  - `PAYMENT RECEIVED` parses `collectedAmount` "5000" to 5000
- [x] T014 Implement `backend/app/payments/clickpesa.py`:
  - `ClickPesaProvider(client_id, api_key, checksum_key, base_url, transport=None)`
  - token cache with a 55 min TTL
  - accept a checksum at the top level or inside `data`
  - map HTTP and network errors to `ProviderError`
- [x] T015 Implement `backend/app/payments/mock.py`. `MockProvider` uses the same wire format as ClickPesa, with checksum key `"mock-dev-checksum-key"` and name `"MOCK"`. Initiate returns PENDING, or FAILED when the phone ends in `0000`. Query returns PENDING. Add `signed_webhook(event, data) -> dict`.
- [x] T016 Implement `backend/app/payments/__init__.py`. `get_provider()` returns a cached ClickPesa provider when the client id and api key are set, and the mock otherwise. Add `set_provider()` as a test override.

## Phase 3: User Story 1: Guardian signs in and sees only their students (P1) 🎯 MVP

**Goal**: phone OTP sign-in and a guardian-scoped student list.
**Independent Test**: two guardians each see only their own student, and the other student returns 404.

- [x] T017 [P] [US1] Write `backend/tests/test_auth.py` (test first) covering:
  - a request for a known phone returns 202 with a 6-digit `dev_code`
  - a request for an unknown phone returns 202 with `dev_code` null
  - the fourth request within the window returns 429
  - a correct verify returns a token, and reusing the code returns 401
  - a wrong code returns 401, and after 5 wrong attempts even the right code returns 401
  - an expired code (expires_at moved back in time) returns 401
  - a token from a newer request is valid
  - `/me` with no token, a bad token or an expired token returns 401
- [x] T018 [P] [US1] Write `backend/tests/test_guardian_portal.py` (test first) covering:
  - `/me/students` lists only linked students, with balances
  - guardian B gets 404 from `/me/students/{A's student}` and from its statement
  - `/me/students/{id}/statement` works for a linked student
- [x] T019 [P] [US1] Create schemas in `backend/app/schemas/auth.py`: OtpRequestIn (phone: PhoneNumber), OtpRequestOut, OtpVerifyIn (code `^\d{6}$`), SessionOut and MeOut.
- [x] T020 [US1] Implement `backend/app/services/auth.py`:
  - `request_otp` applies the rate limit across all of the phone's rows in the window, creates no row for an unknown phone, hashes the code with HMAC, and logs it in dev.
  - `verify_otp` locks the newest live row `FOR UPDATE` and handles attempts and consumption.
  - `issue_token` and `decode_token` use PyJWT HS256, with `typ` "guardian" and `exp` set from `session_ttl_hours`.
- [x] T021 [US1] Add a `CurrentGuardian` dependency to `backend/app/api/deps.py`. It reads the Bearer header, decodes the token and loads the Guardian, and raises `UNAUTHENTICATED` if any of that fails.
- [x] T022 [US1] Create router `backend/app/api/auth.py` with `/auth/otp/request` (202) and `/auth/otp/verify`, and register it in `backend/app/main.py`.
- [x] T023 [US1] Create router `backend/app/api/guardian.py` with `GET /me`, `/me/students`, `/me/students/{id}` and `/me/students/{id}/statement`. Add a helper `linked_student_or_404`, and reuse the student summary builder from `backend/app/api/students.py` and `ledger.statement`. Register the router in `backend/app/main.py`.

## Phase 4: User Story 2: Guardian tops up a pocket (P1)

**Goal**: start a top-up, settle it by webhook or poll, and credit exactly once.
**Independent Test**: mock top-up, simulate success twice, then the balance is +5,000 once. Simulate failure, then the balance is unchanged.

- [x] T024 [P] [US2] Write `backend/tests/test_topups.py` (test first, service and API) covering:
  - `POST /me/topups` returns 201 PENDING with a 20-character alphanumeric order reference starting "KM"
  - the same key returns 200 replayed with the same id, and the same key with a different amount returns 409
  - 999 and 500,001 return 422 `TOPUP_LIMIT`
  - an unlinked student returns 404
  - a payer phone ending 0000 returns 201 FAILED
  - `apply_provider_result` with SUCCEEDED credits the pocket once, sets `journal_entry_id` and posts a TOPUP entry (clearing −amount, pocket +amount)
  - a second SUCCEEDED is a no-op
  - FAILED then a late SUCCEEDED credits
  - an amount mismatch gives FAILED `AMOUNT_MISMATCH` and no credit, and a later success is still no credit
  - SUCCEEDED then FAILED keeps SUCCEEDED
  - refresh on a top-up older than 30 min with the provider still PENDING gives EXPIRED
  - the trial balance totals 0
- [x] T025 [P] [US2] Write `backend/tests/test_webhooks.py` (test first) covering:
  - a bad checksum returns 401 and leaves the top-up PENDING
  - a valid mock-signed PAYMENT RECEIVED returns 200 and SUCCEEDED, and a replay returns 200 with one entry
  - PAYMENT FAILED returns FAILED with the message
  - an unknown order reference returns 200 IGNORED
  - a non-payment event returns 200 IGNORED
  - `/dev/topups/{id}/simulate` SUCCESS and FAILED work, and it returns 404 when `APP_ENV` is not dev
- [x] T026 [P] [US2] Write `backend/tests/test_topup_concurrency.py` (test first). Two threads apply the same SUCCEEDED result at once, and the result is exactly one TOPUP entry and the balance equals the amount (pattern from `backend/tests/test_concurrency.py`).
- [x] T027 [P] [US2] Create schemas in `backend/app/schemas/topups.py`:
  - TopUpIn: amount is a strict int, `payer_phone` is a PhoneNumber
  - TopUpOut, including `student_name` and `replayed`
  - AdminTopUpOut and TopUpPage
  - SimulateIn: `outcome` is SUCCESS or FAILED
- [x] T028 [US2] Implement `backend/app/services/topups.py`. `start_topup` follows research R5: request hash, idempotency, and the race on the unique key resolved by re-reading the existing row. Write helper `_settle(session, topup, result)` with the state machine from data-model.md, which posts the ledger entry with `commit=False`. Then:
  - `apply_provider_result(session, order_reference, result)` locks the row `FOR UPDATE`.
  - `handle_webhook(session, body)` calls `provider.parse_webhook`, then `apply_provider_result`, and returns the status or IGNORED.
  - `refresh_topup` follows research R6.
- [x] T029 [US2] Add `POST /me/topups`, `GET /me/topups`, `GET /me/topups/{id}` and `POST /me/topups/{id}/refresh` to `backend/app/api/guardian.py`. Top-ups are scoped to the guardian, and another guardian's top-up returns 404.
- [x] T030 [US2] Create router `backend/app/api/webhooks.py` with `POST /webhooks/clickpesa`. It reads the raw JSON body, maps `BadSignature` to 401 `BAD_SIGNATURE`, and calls `handle_webhook`. Register it in `backend/app/main.py`.
- [x] T031 [US2] Add `POST /dev/topups/{id}/simulate` to `backend/app/api/dev.py`. It builds a `MockProvider.signed_webhook` payload and calls `handle_webhook`. It returns 409 `PROVIDER_MISMATCH` when the active provider is not the mock.

## Phase 5: User Story 3: Statement and pocket transfer for guardians (P2)

**Goal**: guardians move money between their students' pockets.
**Independent Test**: after a top-up, moving 2,000 from MEALS to TRANSIT gives the expected balances, and overdraft returns 409.

- [x] T032 [P] [US3] Extend `backend/tests/test_guardian_portal.py` (test first):
  - `POST /me/transfers` moves money and a replay is idempotent
  - insufficient funds returns 409
  - another guardian's student returns 404
- [x] T033 [US3] Add `POST /me/transfers` to `backend/app/api/guardian.py`. It reuses `ledger.transfer_between_pockets` with `guardian_id=current.id` and `guardian_authorised=True`, after the link check, and uses `respond()` from `backend/app/api/ledger.py`.

## Phase 6: User Story 4: Admin top-up list (P3)

**Goal**: a read-only top-up list with a status filter.
**Independent Test**: one succeeded and one failed top-up are both listed, and the FAILED filter shows one.

- [x] T034 [P] [US4] Write `backend/tests/test_admin_topups.py` (test first): newest first, the status filter works, and pagination totals are correct.
- [x] T035 [US4] Create router `backend/app/api/topups_admin.py` with `GET /admin/topups?status=&page=&page_size=`, and register it in `backend/app/main.py`.

## Phase 7: Frontend

- [x] T036 Extend `frontend/src/lib/api.ts` with an optional `token` option that sets the `Authorization` header, and an `Idempotency-Key` helper if it is missing. Create `frontend/src/lib/session.ts` to get, set and clear the token in localStorage.
- [x] T037 [P] Add Swahili and English labels to `frontend/src/lib/i18n.ts` for login, top-up, statuses, simulate, transfer and the admin top-ups page.
- [x] T038 [US1] Create `frontend/src/app/guardian/login/page.tsx`: a phone step, then a code step, showing `dev_code` when one is returned, and redirecting to `/guardian` on success.
- [x] T039 [US1] Create `frontend/src/app/guardian/layout.tsx` and `frontend/src/app/guardian/page.tsx`: the student list with balances, sign out, and a redirect to login on 401.
- [x] T040 [US2] Create `frontend/src/app/guardian/students/[id]/page.tsx` (await the params Promise) and `student-view.tsx` (client, inside Suspense). It has:
  - balances
  - a top-up form with a fresh idempotency key per submission
  - status polling every 3 s while PENDING
  - "Check status" (refresh)
  - dev "Simulate success" and "Simulate failure" buttons
  - the top-up history
- [x] T041 [US3] Add the pocket transfer form and the per-pocket statement table to `frontend/src/app/guardian/students/[id]/student-view.tsx`.
- [x] T042 [US4] Create `frontend/src/app/admin/topups/page.tsx` with a status filter, a table and pagination, and link it from `frontend/src/app/admin/layout.tsx`.

## Phase 8: Polish

- [x] T043 Run `cd backend; uv run pytest; uv run ruff check .` until all green.
- [x] T044 Run `cd frontend; npx next typegen; npx tsc --noEmit; npm run lint` until clean.
- [x] T045 Run the quickstart demo against a live API and the dev server, and run the DART/BRT grep.
- [x] T046 Update `README.md`: Phase 2 ✅, the guardian portal URL, and the env variables.

## Dependencies

- Setup (T001–T003) comes before Foundational (T004–T016).
- Foundational comes before every story.
- US1 (T017–T023) comes before US2, US3 and US4, because the guardian routes need `CurrentGuardian`.
- US2 (T024–T031) depends on the payments package (T010–T016).
- US3 and US4 are independent of each other and only need US1. US4's test data needs US2's service.
- Each frontend task follows its backend story.

## Parallel examples

- Foundational: T010 and T013 (test files), then T011 and T015.
- US1: T017, T018 and T019 together.
- US2: T024, T025, T026 and T027 together, then T028, then T029, T030 and T031.

## Implementation strategy

The MVP is US1 + US2 (sign in, top up, credit once). US3 and US4 are small increments on top. Run the test suite after each phase.
