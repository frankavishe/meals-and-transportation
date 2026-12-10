# Tasks: Canteen Point of Sale

**Input**: Design documents from `specs/003-canteen-pos/`
**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/api.md, quickstart.md

**Tests**: Constitution Principle VI requires test-first for money, so test tasks come before implementation in each phase and must fail first. Backend tests run against the real Postgres `kadi_test`.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[USn]**: the user story from spec.md

## Phase 1: Setup

- [X] T001 Add settings to `backend/app/config.py`:
  - `device_secret_master` with a dev placeholder constant `DEV_DEVICE_SECRET`. An empty value means the placeholder, using the same validator pattern as `auth_secret`. Raise at import when `app_env != "dev"` and the placeholder is in use.
  - `device_clock_skew_s: int = 300`
  - `device_nonce_ttl_min: int = 10`

  Document `DEVICE_SECRET_MASTER` in `backend/.env.example`.
- [X] T002 [P] Add error codes to `STATUS_BY_CODE` in `backend/app/ledger/errors.py`: `DEVICE_UNAUTHORISED` 401, `DEVICE_CLOCK_SKEW` 401, `CARD_UNKNOWN` 404, `CARD_BLOCKED` 409, `WRONG_SCHOOL` 403, `ITEM_NOT_ALLOWED` 409, `ITEM_UNAVAILABLE` 409, `NO_MEAL_SESSION` 409, `MEAL_ALREADY_TAKEN` 409, `DAILY_LIMIT_EXCEEDED` 409, `SESSION_OVERLAP` 422 and `ALREADY_VOIDED` 409. Give `DomainError` an optional `extra: dict | None = None` field, and have the handler in `backend/app/main.py` merge it into the JSON body. This carries `menu_item_id` and `remaining_today`.
- [X] T003 [P] Create `backend/app/models/canteen.py` with the constant `ALLERGENS = ("PEANUT","TREE_NUT","MILK","EGG","FISH","SHELLFISH","WHEAT","SOY","SESAME")` and a SQL helper string for CHECK constraints. The models come in T005.

## Phase 2: Foundational (blocks all stories)

- [X] T004 Add `MEAL_PURCHASE = "MEAL_PURCHASE"` to `ENTRY_TYPES` and to `ck_journal_entries_type` in `backend/app/models/ledger.py`.
- [X] T005 Add models to `backend/app/models/canteen.py`, export them from `backend/app/models/__init__.py`, and add the limit columns:
  - `School.daily_meal_limit` (BIGINT, nullable, CHECK "> 0 when set") in `backend/app/models/school.py`
  - `Student.guardian_daily_meal_limit` (BIGINT, nullable, CHECK "> 0 when set") in `backend/app/models/people.py`

  The models, with their constraints from data-model.md:
  - `Canteen`: school_id FK not null, name 1–200 characters, unique (school_id, name).
  - `MealSession`: canteen_id FK; code CHECK `code ~ '^[A-Z_]{2,20}$'`, unique (canteen_id, code); start_time and end_time `time`, CHECK `start_time < end_time`.
  - `MenuItem`: name 1–100 characters; price BIGINT CHECK `price > 0`; is_meal bool default false; allergens `ARRAY(Text)` not null default `{}`, CHECK `allergens <@ ARRAY[<ALLERGENS>]::text[]`; active default true; created_at and updated_at.
  - `StudentAllergen`: PK (student_id, allergen); CHECK `allergen IN (<ALLERGENS>)`.
  - `Device`: kind CHECK `kind IN ('CANTEEN')`; canteen_id, with CHECK `kind <> 'CANTEEN' OR canteen_id IS NOT NULL`; label 1–100 characters; status CHECK `status IN ('ACTIVE','REVOKED')` default ACTIVE; created_at, last_seen_at, revoked_at. **No secret column.**
  - `DeviceNonce`: PK (device_id, nonce); nonce 16–64 characters; created_at indexed.
  - `Sale`:
    - device_id, canteen_id, student_id and card_id FKs, all not null;
    - client_sale_id uuid, unique (device_id, client_sale_id);
    - request_hash (64), total BIGINT CHECK `total > 0`, session_code nullable;
    - status CHECK `status IN ('POSTED','VOIDED')` default POSTED;
    - journal_entry_id FK not null unique, void_entry_id FK nullable unique, CHECK `(status = 'VOIDED') = (void_entry_id IS NOT NULL)`;
    - void_reason ≤ 300 characters, created_at, voided_at;
    - indexes on (student_id, created_at) and (canteen_id, created_at);
    - relationship `items`.
  - `SaleItem`: bigserial id; sale_id FK indexed; menu_item_id FK; name, unit_price (> 0) and is_meal snapshots; qty CHECK `qty BETWEEN 1 AND 20`.
- [X] T006 Write migration `backend/migrations/versions/0003_canteen.py` (revision "0003", down_revision "0002"). It replaces `ck_journal_entries_type` to add 'MEAL_PURCHASE', adds the two limit columns with their checks, creates the 8 tables with their constraints and indexes, and includes a full downgrade. Check it with `uv run alembic upgrade head` and `uv run alembic downgrade -1`, then upgrade again on the dev database.
- [X] T007 Add `sale_items, sales, device_nonces, devices, student_allergens, menu_items, meal_sessions, canteens` to `TABLES` in `backend/tests/conftest.py`, before `cards`.
- [X] T008 Write `backend/tests/test_device_auth.py` (test first) against a tiny signed probe route `GET /terminal/canteen/menu`, which may answer 200 with an empty menu at this stage. It covers:
  - a valid signature gets 200 and sets `last_seen_at`;
  - each header missing gets 401 `DEVICE_UNAUTHORISED`;
  - a wrong signature, a tampered body or path, or the secret of another device gets 401;
  - an unknown device id or a revoked device gets 401;
  - a timestamp 301 s old or in the future gets 401 `DEVICE_CLOCK_SKEW`;
  - the same nonce twice: the second request gets 401;
  - a nonce shorter than 16 characters, longer than 64, or with characters outside `[A-Za-z0-9-]` gets 401;
  - `derive_secret` is deterministic per device and differs between devices.
- [X] T009 Implement `backend/app/services/device_auth.py`:
  - `derive_secret(device_id) -> str`, as HMAC-SHA256(master, "device:"+id) in hex;
  - `string_to_sign(method, path, ts, nonce, body: bytes)`;
  - `sign(secret, ...)`;
  - `verify_request(session, *, device_id, ts, nonce, signature, method, path, body, now)`. It checks in research R3 order (the header check includes the nonce format `^[A-Za-z0-9-]{16,64}$`), then inserts the nonce, prunes nonces older than `device_nonce_ttl_min`, updates `last_seen_at` and commits. It returns the `Device`.
- [X] T010 Add `current_device` / `CurrentDevice` to `backend/app/api/deps.py`. It reads the `X-Device-Id`, `X-Timestamp`, `X-Nonce` and `X-Signature` headers, reads the raw body with `await request.body()` (an async dependency) and calls `verify_request`. Wrong or missing values give `DomainError("DEVICE_UNAUTHORISED", "Device not authorised")`. Also create `backend/app/api/terminal_canteen.py` with a stub `GET /terminal/canteen/menu` that depends on `CurrentDevice` and returns `{"canteen": …, "device": …, "items": []}`, and register it in `backend/app/main.py`, so T008 has a signed route. T018 completes it.
- [X] T011 Create `backend/app/schemas/canteen.py`. It holds Pydantic models for every shape in contracts/api.md:
  - `CanteenIn/Out`, `SessionIn/Out` (`time` fields serialised "HH:MM");
  - `ItemIn/Patch/Out` (price uses `Amount`; allergens `list[Literal[...ALLERGENS]]` with no duplicates);
  - `DeviceIn/Out`, `DeviceRegistered`;
  - `MenuOut`, `LookupIn` (`card_uid: NfcUid`), `LookupOut`;
  - `SaleIn` (items 1–20, qty 1–20, no duplicate ids), `SaleItemOut`, `SaleOut`, `SalePage`;
  - `VoidIn` (reason 1–300);
  - `CanteenSettingsOut`, `AllergensIn`, `MealLimitIn` (`Amount | None`), `SchoolLimitIn`.
- [X] T012 Create `backend/app/services/canteen.py` with the admin basics the factories need:
  - `create_canteen`; a unique violation gives `DUPLICATE`;
  - `create_session`, which validates the code and refuses overlap with `SESSION_OVERLAP`;
  - `create_item`;
  - `register_device`, which returns `(device, derive_secret(id))`.

  Also create `backend/app/api/canteens_admin.py` with `POST /admin/canteens`, `POST /admin/canteens/{id}/sessions`, `POST /admin/canteens/{id}/items` and `POST /admin/canteens/{id}/devices`, and register the router in `backend/app/main.py`.
- [X] T013 Extend `backend/tests/factories.py` with:
  - `make_canteen(client, school)`;
  - `make_session(client, canteen, code, start, end)`;
  - `make_item(client, canteen, name, price, is_meal=False, allergens=())`;
  - `register_device(client, canteen) -> {"id","secret"}`;
  - `issue_card(client, student, uid)`;
  - `signed(client, device, method, path, json=None, headers=None, ts=None, nonce=None)`, which serialises the body itself and signs exactly those bytes;
  - `canteen_setup(client)`, which returns school, guardian, student (Meals credited), card, canteen with one `ALLDAY` session from 00:00 to 23:59:59.999999, and device, so time doesn't make tests flaky.

  Also add a module-level `clock()` (returns `datetime.now(DAR)`) to `backend/app/services/canteen.py`. Every service function uses it when `now` is not passed, so HTTP tests can monkeypatch `app.services.canteen.clock` to fix the time.

**Checkpoint**: run `uv run pytest tests/test_device_auth.py`; it passes, and the earlier suites stay green.

## Phase 3: User Story 1 - Cashier charges a meal with a card tap (P1) 🎯 MVP

**Goal**: A signed terminal charges the Meals pocket for chosen items exactly once.
**Independent test**: Credit Meals 5,000 and sell a 1,500 lunch. Meals is 3,500, there is one `MEAL_PURCHASE` statement line, and the trial balance is 0.

- [X] T014 [P] [US1] Write `backend/tests/test_canteen_sales.py` (test first), covering:
  - a happy sale gives 201 with the SaleOut shape, `meals_balance_after` 3,500, the statement line `MEAL_PURCHASE` −1,500 with description "Canteen: <name>", and MERCHANT_PAYABLE +1,500;
  - the trial balance is 0;
  - the UID is accepted with colons and lowercase;
  - insufficient funds gives 409 and no sale row;
  - an unknown card gives 404 `CARD_UNKNOWN`;
  - a BLOCKED card, or a REPLACED card after `replace`, gives 409 `CARD_BLOCKED`;
  - a student of another school gives 403 `WRONG_SCHOOL`;
  - an inactive item or another canteen's item gives 409 `ITEM_UNAVAILABLE` with `menu_item_id`;
  - the same Idempotency-Key and body gives 200 `replayed: true` and one charge;
  - the same key with another body gives 409 `IDEMPOTENCY_CONFLICT`;
  - the same client_sale_id from two different devices gives two separate sales;
  - a missing Idempotency-Key gives 422;
  - an empty items list or qty 0 gives 422;
  - the Transit balance is untouched.
- [X] T015 [P] [US1] Write `backend/tests/test_canteen_lookup.py` (test first). It checks:
  - `GET /terminal/canteen/menu` lists only active items, without allergens, plus the current session;
  - `POST /terminal/canteen/lookup` returns first_name (first token only), class_name, meals_balance, spent_today, remaining_today (null when no limit), current_session and meal_taken_this_session;
  - the response JSON contains no key named `allergens`, and none of `full_name`, guardian data or transit;
  - unknown, blocked and wrong-school cards get the same codes as a sale.
- [X] T016 [US1] Implement the helpers in `backend/app/services/canteen.py`:
  - `current_session(session, canteen_id, now)`;
  - `today_bounds(now)` using `DAR`;
  - `resolve_card(session, uid, canteen)`, which refuses with `CARD_UNKNOWN`, `CARD_BLOCKED` or `WRONG_SCHOOL`;
  - `first_name(full_name)`;
  - `menu(session, device, now)`;
  - `lookup(session, device, uid, now)`. At this stage the limit, session and meal fields come from simple queries, and US2 fills in the rules.
- [X] T017 [US1] Implement `charge(session, *, device, card_uid, items, client_sale_id, now)` in `backend/app/services/canteen.py`. The steps:
  1. `request_hash` = sha256 of canonical JSON (uid, sorted items).
  2. Replay check by (device_id, client_sale_id): the same hash returns `(sale, True)`, and a different hash raises `IDEMPOTENCY_CONFLICT`.
  3. `resolve_card`.
  4. `SELECT students … FOR UPDATE` (research R1), then **re-check** (device_id, client_sale_id) under the lock and return the replay if a concurrent twin has already committed.
  5. Load the items: active and in this canteen, else `ITEM_UNAVAILABLE`.
  6. Total = Σ price × qty.
  7. Call the rule hook `check_rules(...)`, a no-op stub filled in by US2.
  8. `post_entry(commit=False)` with key `meal:<device_id>:<client_sale_id>`, type `MEAL_PURCHASE`, postings `[(meals, -total), (merchant, +total)]`, and a payload of device, client_sale_id, student, items and total.
  9. Insert the `Sale` and `SaleItem` snapshots, then commit.
  10. Catch an IntegrityError on `uq_sales_device_client` or on the `sales.journal_entry_id` unique, roll back, and return the winner as a replay (hash checked as in step 2).
- [X] T018 [US1] Create `backend/app/api/terminal_canteen.py` with `GET /terminal/canteen/menu`, `POST /terminal/canteen/lookup` and `POST /terminal/canteen/sales`, all using `CurrentDevice`. Sales need an `IdempotencyKey` that is a UUID (else 422), return 201 or 200 (replay) and build `SaleOut` with `meals_balance_after`. Register the router in `backend/app/main.py`.
- [X] T019 [P] [US1] Create `frontend/src/lib/terminal.ts`:
  - `loadDevice` / `saveDevice` / `forgetDevice` under localStorage `kadi.terminal`;
  - `signedFetch(method, path, body?)`, using WebCrypto HMAC-SHA256 over `METHOD\nPATH\nTS\nNONCE\nsha256hex(body)` and sending exactly the signed body string, which reuses `BASE` from `lib/api.ts`;
  - `nfcSupported()`;
  - `scanCardOnce(signal)`, which wraps `NDEFReader.scan()` and resolves with `serialNumber`;
  - a type declaration for `NDEFReader`;
  - `newSaleId()` via `crypto.randomUUID()`.
- [X] T020 [P] [US1] Add `frontend/src/app/manifest.ts` (name "Kadi Moja", short_name "Kadi", start_url "/terminal/canteen", display "standalone", orientation "portrait", theme and background colours, icons) and add `frontend/public/icon-192.png` and `frontend/public/icon-512.png`. They are plain brand-colour squares with a light inner square, written by a short throwaway Python script (stdlib `zlib` + `struct` PNG writer, no Pillow) run from the scratchpad. Only the PNGs are committed.
- [X] T021 [US1] Build the terminal UI. `frontend/src/app/terminal/canteen/page.tsx` is a server shell with a Suspense boundary. `frontend/src/app/terminal/canteen/terminal.tsx` is a client component:
  - setup form (device id and secret) shown when there is no device saved;
  - menu grid with the current session badge;
  - cart with quantities and total;
  - a **Tap card** button using Web NFC, disabled with an explanation when unsupported;
  - a **Simulate tap** UID input;
  - a lookup preview card, then a **Charge** button. The client_sale_id is created once per confirmed cart and reused on retry;
  - a result screen showing paid with the new balance, or the refusal with its message;
  - offline detection via `navigator.onLine`, with a banner and charging disabled;
  - "forget device".
- [X] T022 [P] [US1] Add sw/en labels to `frontend/src/lib/i18n.ts` for the terminal strings and every refusal code: `CARD_UNKNOWN`, `CARD_BLOCKED`, `WRONG_SCHOOL`, `ITEM_NOT_ALLOWED`, `ITEM_UNAVAILABLE`, `NO_MEAL_SESSION`, `MEAL_ALREADY_TAKEN`, `DAILY_LIMIT_EXCEEDED`, `INSUFFICIENT_FUNDS`, `DEVICE_UNAUTHORISED`, `DEVICE_CLOCK_SKEW` and the offline message.

**Checkpoint**: US1 tests pass. The desktop simulate-tap sale works against the API.

## Phase 4: User Story 2 - The school's meal rules are enforced at the counter (P1)

**Goal**: One meal per session, meals only in sessions, a daily limit (the min of school and guardian), allergen blocking, all safe under concurrency.
**Independent test**: Quickstart steps 7–9.

- [X] T023 [P] [US2] Write `backend/tests/test_canteen_rules.py` (test first). It calls the service with a fixed `now` and HTTP where convenient, and sets limits and allergens directly in the database so it does not depend on US3 and US4. It covers:
  - a second meal in the same session gives `MEAL_ALREADY_TAKEN`;
  - a meal with qty 2 in one sale gives `MEAL_ALREADY_TAKEN`;
  - a meal in another session the same day is allowed;
  - a meal at 11:59 with LUNCH 12:00–14:00 and no other session gives `NO_MEAL_SESSION`, and at 12:00 it is allowed, at 14:00 refused;
  - a snack outside sessions is allowed;
  - the limit: school only, guardian only, both (the lower applies), and neither (unlimited);
  - `DAILY_LIMIT_EXCEEDED` carries `remaining_today`;
  - a VOIDED sale (set in the database) does not count towards the limit or the meal rule;
  - yesterday's sales do not count (by Dar day);
  - a student allergen matching an item tag gives 409 `ITEM_NOT_ALLOWED` with `menu_item_id`, and the detail string contains no allergen name;
  - an item with an allergen the student doesn't have is allowed;
  - the lookup reflects `meal_taken_this_session` and `remaining_today`.
- [X] T024 [P] [US2] Write `backend/tests/test_canteen_concurrency.py` (test first, threads and a barrier as in `test_topup_concurrency.py`). It covers:
  - two devices selling a meal to one student in one session at once: exactly one succeeds and the other gets `MEAL_ALREADY_TAKEN`;
  - two snack sales that each fit the limit but not together: exactly one succeeds;
  - two sales that together overdraw Meals: one succeeds;
  - the same client_sale_id sent concurrently: one charge;
  - after each case, the trial balance is 0 and Meals is never negative.
- [X] T025 [US2] Implement `effective_limit(student)`, `spent_today` and `meals_taken(session_code)`, and replace the `check_rules` stub in `backend/app/services/canteen.py`. The order is:
  1. allergens (`ITEM_NOT_ALLOWED`, carrying the first offending item id);
  2. session (`NO_MEAL_SESSION`);
  3. one meal (`MEAL_ALREADY_TAKEN`);
  4. limit (`DAILY_LIMIT_EXCEEDED` with `remaining_today`).

  All checks run after the student row lock. Use the same helpers in `lookup`.
- [X] T026 [US2] Make the terminal UI in `frontend/src/app/terminal/canteen/terminal.tsx` show the refusal details: highlight the offending item for `ITEM_NOT_ALLOWED` and `ITEM_UNAVAILABLE`, and show the remaining amount for `DAILY_LIMIT_EXCEEDED`. The preview shows "meal already taken this session" before charging.

**Checkpoint**: US1 and US2 tests pass, including the concurrency tests.

## Phase 5: User Story 3 - Administrator sets up the canteen and registers terminals (P2)

**Goal**: Canteen, sessions, menu, school limit and device life cycle are managed from the admin UI.
**Independent test**: Create a canteen, a session and items, and register a device whose menu shows them. Revoke it and the next request gets 401.

- [X] T027 [P] [US3] Write `backend/tests/test_canteen_admin.py` (test first), covering:
  - canteen create, list by school and detail (sessions, items with allergens, devices);
  - a duplicate canteen name in a school gives 409;
  - session: bad code gives 422, start ≥ end gives 422, overlap on create and on PATCH gives 422 `SESSION_OVERLAP`, a duplicate code gives 409, delete gives 204;
  - item: price 0, −1 or 10.5 gives 422, an unknown allergen gives 422, a duplicate allergen gives 422;
  - PATCH deactivates an item and it disappears from the terminal menu; a past sale still shows its name;
  - device register returns the secret, and `GET /admin/devices` and the canteen detail never include a `secret` key;
  - revoke → the terminal gets 401, and revoking again gives 200;
  - `PUT /schools/{id}/meal-limit` sets and clears the limit (0 gives 422, an unknown school gives 404).
- [X] T028 [US3] Complete the admin service and routes in `backend/app/services/canteen.py` and `backend/app/api/canteens_admin.py`:
  - list and detail of canteens;
  - PATCH and DELETE of sessions, with the overlap check excluding the session itself;
  - PATCH of items;
  - `GET /admin/devices`;
  - `POST /admin/devices/{id}/revoke`;
  - `PUT /schools/{id}/meal-limit` in `backend/app/api/schools.py`.
- [X] T029 [P] [US3] Add `POST /dev/canteen/seed` to `backend/app/api/dev.py`, dev only. It creates the canteen, BREAKFAST 06:00–09:00, LUNCH 11:00–15:00, the four items from contracts/api.md and a device, and returns `{canteen, device, secret}`. Cover it in `backend/tests/test_canteen_admin.py`.
- [X] T030 [US3] Build the admin UI:
  - `frontend/src/app/admin/canteens/page.tsx`: pick a school, list its canteens, create a canteen, and set the school daily meal limit.
  - `frontend/src/app/admin/canteens/[id]/page.tsx` plus a client view:
    - a sessions table with add, edit and delete;
    - a menu table with add, edit and activate/deactivate, and allergen checkboxes;
    - devices with register and a one-time secret dialog, which shows the device id and secret with copy buttons and the warning "shown once", plus revoke.

  Add a "Canteens" nav link in `frontend/src/app/admin/layout.tsx`, and i18n labels.

**Checkpoint**: US3 tests pass. The quickstart steps for setup work in the UI.

## Phase 6: User Story 4 - Guardian sets allergens and a daily meal limit (P2)

**Goal**: Guardians manage their linked students' allergens and daily limit.
**Independent test**: Set PEANUT and 2,000 as a guardian, and the terminal refuses accordingly. Another guardian gets 404.

- [X] T031 [P] [US4] Write `backend/tests/test_guardian_canteen.py` (test first), covering:
  - `GET /me/students/{id}/canteen-settings` shape, including the school and effective limits and `allergen_options`;
  - PUT allergens replaces the set, and an empty list clears it;
  - an unknown allergen gives 422;
  - PUT meal-limit sets it, `null` clears it, and 0, −5 or 10.5 give 422;
  - an unlinked guardian gets 404 on all three routes;
  - two linked guardians set 3,000 then 1,500: the student's limit is 1,500 (the last saved wins);
  - no token gives 401;
  - after the PUTs, a terminal sale with a peanut item gives `ITEM_NOT_ALLOWED`, and one over 2,000 gives `DAILY_LIMIT_EXCEEDED`.
- [X] T032 [US4] Add `canteen_settings`, `set_allergens` (replace in one transaction) and `set_guardian_limit` to `backend/app/services/canteen.py`. Add the routes `GET /me/students/{id}/canteen-settings`, `PUT /me/students/{id}/allergens` and `PUT /me/students/{id}/meal-limit` to `backend/app/api/guardian.py`, using `linked_student_or_404`.
- [X] T033 [US4] Add a "Canteen settings" section to `frontend/src/app/guardian/students/[id]/student-view.tsx`: allergen checkboxes (with localised allergen names), a daily limit input with save and clear, the school default and effective limit with the note "the lower one applies", and sw/en labels in `frontend/src/lib/i18n.ts`.

**Checkpoint**: US4 tests pass. Quickstart step 4 works.

## Phase 7: User Story 5 - Administrator reviews and voids canteen sales (P3)

**Goal**: Admins list sales and void mistakes through a reversal.
**Independent test**: Sell 1,500 and void it. Meals is restored, the statement has a REVERSAL, the status is VOIDED, and a second void is refused.

- [X] T034 [P] [US5] Write `backend/tests/test_canteen_void.py` (test first), covering:
  - `GET /admin/sales` filters by canteen, date (Dar) and status, newest first, with pagination and `student_name`;
  - void gives 200 VOIDED with `void_entry_id`, `void_reason` and `voided_at`; Meals is restored; the statement shows `REVERSAL` +1,500; MERCHANT_PAYABLE is back to 0;
  - the same Idempotency-Key returns the same result, with one REVERSAL entry only, whose `idempotency_key` equals the header;
  - another key on a voided sale gives 409 `ALREADY_VOIDED`;
  - a key already used by another sale's void gives 409 `IDEMPOTENCY_CONFLICT`;
  - two concurrent voids of one sale with different keys: one succeeds and the other gets `ALREADY_VOIDED`;
  - an unknown sale gives 404, an empty reason gives 422;
  - after a void, the student may buy a meal again in the same session;
  - a void racing a new sale for the same student (threads): both finish without deadlock and the balances are consistent;
  - the trial balance is 0.
- [X] T035 [US5] Implement `list_sales` and `void_sale(session, *, sale_id, reason, key)` in `backend/app/services/canteen.py`:
  1. Lock the sale `FOR UPDATE`.
  2. If it is VOIDED: when `key` equals the void entry's `idempotency_key`, return the sale as a replay; otherwise raise `ALREADY_VOIDED`.
  3. Call `reverse_entry(key=<Idempotency-Key header>, entry_id=sale.journal_entry_id, reason=reason, commit=False)`. First add a `commit: bool = True` keyword to `reverse_entry` in `backend/app/ledger/service.py`, passed through to `post_entry`. Existing callers are unchanged, and `backend/tests/test_ledger_commit_flag.py` gets a case for it. A key reused from an unrelated entry raises `IDEMPOTENCY_CONFLICT` from the ledger.
  4. Set status, void_entry_id, void_reason and voided_at, then commit.

  Add `GET /admin/sales` and `POST /admin/sales/{id}/void` to `backend/app/api/canteens_admin.py`.
- [X] T036 [US5] Build `frontend/src/app/admin/sales/page.tsx`: filters for canteen, date and status, a table (time, student, device, items, total, status), and a void button with a reason prompt (an inline form, not `window.prompt`). Add a nav link and i18n labels.

**Checkpoint**: All story tests pass.

## Phase 8: Polish & Cross-Cutting

- [X] T037 Run `cd backend; uv run ruff check . ; uv run pytest`. The whole suite is green, including Phases 1 and 2.
- [X] T038 Run `cd frontend; npx next typegen; npx tsc --noEmit; npm run lint`. All clean. The frontend has no test runner yet, as in 002: the constitution's "frontend tests" gate is met by type checking and lint until Playwright arrives in a later phase. Say so in the milestone report.
- [X] T039 Run `git grep --untracked -n -i -E "\bdart\b|\bbrt\b"`. No matches (Principle I).
- [X] T040 Run the quickstart desktop demo (steps 1–13) against the running API and web app, and record the results. Time the tap-to-paid response (SC-001, target < 3 s, from the browser network timing of `POST /terminal/canteen/sales`) and a full one-meal sale from item pick to the paid screen (SC-002, target < 15 s). Record both in a "Measured" note at the end of `specs/003-canteen-pos/quickstart.md`. Run the Android Web NFC tap if a device is available; otherwise report it as not run.
- [X] T041 [P] Update `README.md`: mark phase 3 `003-canteen-pos` ✅ with a demo link to `specs/003-canteen-pos/quickstart.md`, and note `DEVICE_SECRET_MASTER` in the setup section.
- [X] T042 [P] Update the project memory file with the phase 3 status. Prepare the commit message for the owner. **Do not stage, commit or push.**

## Dependencies

- Setup (T001–T003) → Foundational (T004–T013) → every story.
- US1 (T014–T022) is the MVP. US2 (T023–T026) extends `charge` and `lookup`, so it comes after T017.
- US3 (T027–T030), US4 (T031–T033) and US5 (T034–T036) depend only on Foundational plus `charge` (T017) for their end-to-end assertions. They can run in any order after US1.
- Polish comes last.

Within a story, tests come first and must fail, then services, then routes, then UI.

## Parallel examples

- Setup: T002 ∥ T003.
- US1: T014 ∥ T015 (tests), then T019 ∥ T020 ∥ T022 (frontend files) while T016–T018 are done on the backend.
- US2: T023 ∥ T024.
- After US1: US3, US4 and US5 test files (T027, T031, T034) can be written in parallel.

## Implementation strategy

1. **MVP**: Phases 1–3 give a signed terminal that charges Meals with simulate tap. Stop and check against the US1 independent test.
2. Add US2 for the rules, which completes the P1 milestone (the safe tap to pay).
3. Add US3, then US4, then US5. Each is checked at its checkpoint.
4. Polish, then hand the commit message to the owner.
