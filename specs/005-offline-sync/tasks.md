# Tasks: Offline Terminals and Sync

**Input**: Design documents from `specs/005-offline-sync/`
**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/api.md, quickstart.md

**Tests**: Constitution Principle VI requires test-first for sync logic. In each phase the test tasks come before the implementation, and they must fail first. Backend tests run against the real Postgres `kadi_test`. The frontend offline rules are tested with `node --test`.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[USn]**: the user story from spec.md

## Phase 1: Setup

- [X] T001 Add `ALREADY_REVIEWED` 409 and `PASS_UNKNOWN` 422 to `STATUS_BY_CODE` in `backend/app/ledger/errors.py`.
- [X] T002 [P] Frontend test runner:
  - add `"test": "node --test src/**/*.test.ts"` to `frontend/package.json` scripts;
  - add `"allowImportingTsExtensions": true` to `frontend/tsconfig.json` compilerOptions (valid with `noEmit`);
  - confirm `npx tsc --noEmit` still passes.

## Phase 2: Foundational (blocks all stories)

- [X] T003 Test first, in `backend/tests/test_ledger_allow_negative.py`:
  - `post_entry(..., allow_negative=True)` lets a student pocket go below 0;
  - the default still refuses with `INSUFFICIENT_FUNDS`;
  - a pocket at −500 refuses any online debit (a transfer, and a dev-credit reversal), and a 2,000 credit brings it to 1,500.
- [X] T004 Add the keyword `allow_negative: bool = False` to `post_entry` in `backend/app/ledger/service.py`, and skip the student-pocket negative check when it is True. Document it as "offline sync only".
- [X] T005 Models:
  - Create `backend/app/models/offline.py` with:
    - `OfflineLimitDefault`: `pocket` VARCHAR(10) PK CHECK `pocket IN ('MEALS','TRANSIT')`, `amount` BIGINT NOT NULL CHECK `amount >= 0`, `updated_at`.
    - `OfflineException`:
      - id; `device_id` FK NOT NULL;
      - `sale_id` FK UNIQUE NULL and `ride_id` FK UNIQUE NULL, with CHECK `(sale_id IS NULL) <> (ride_id IS NULL)`;
      - `student_id` FK NOT NULL;
      - `codes` VARCHAR(30)[] NOT NULL, CHECK `cardinality(codes) >= 1`;
      - `status` VARCHAR(10) CHECK `status IN ('OPEN','REVIEWED')`, default OPEN;
      - `note` VARCHAR(300) NULL and `reviewed_at`, with CHECK `(status = 'REVIEWED') = (reviewed_at IS NOT NULL AND note IS NOT NULL)`;
      - `created_at`; index (status, created_at).
    - `SyncRejection`:
      - id; `device_id` FK NOT NULL; `client_id` UUID NOT NULL, UNIQUE (device_id, client_id);
      - `seq` INTEGER CHECK `seq >= 1`; `tapped_at`;
      - `code` VARCHAR(30); `detail` VARCHAR(300); `payload` JSONB;
      - `created_at`; index (device_id, seq).
    - Constants: `EXCEPTION_CODES`, `REJECTION_CODES`, `OPEN`, `REVIEWED`.
  - Export the models from `backend/app/models/__init__.py`.
- [X] T006 Extend models:
  - `Card` in `backend/app/models/card.py`: `offline_limit_meals` and `offline_limit_transit`, BIGINT NULL, CHECK `>= 0`.
  - `Device` in `backend/app/models/canteen.py`: `last_refresh_at` and `last_sync_at` (timestamptz NULL), and `reported_queue_length` INTEGER NOT NULL DEFAULT 0, CHECK `>= 0`.
  - `Sale` (`backend/app/models/canteen.py`) and `Ride` (`backend/app/models/transit.py`):
    - `offline` BOOLEAN NOT NULL DEFAULT false;
    - `device_seq` INTEGER NULL, CHECK `device_seq >= 1`;
    - `synced_at` and `device_tapped_at`, timestamptz NULL;
    - CHECK `offline = (device_seq IS NOT NULL) AND offline = (synced_at IS NOT NULL)`;
    - partial index (device_id, device_seq) WHERE device_seq IS NOT NULL.
- [X] T007 Write migration `backend/migrations/versions/0005_offline_sync.py` (down_revision = 0004). It creates the three tables, adds the columns and CHECKs from T005–T006, and seeds `offline_limit_defaults` with ('MEALS', 2000) and ('TRANSIT', 1000). Write a working downgrade.
- [X] T008 Update `backend/tests/conftest.py`:
  - add `offline_exceptions` and `sync_rejections` to `TABLES` (before `sales` and `rides`);
  - add `offline_limit_defaults` too, and re-insert ('MEALS',2000) and ('TRANSIT',1000) after the TRUNCATE.

  Run the whole suite: all 341 existing tests stay green.
- [X] T009 [P] Create `backend/app/schemas/offline.py` with the Pydantic models from contracts/api.md:
  - `CanteenCardOut` / `DaladalaCardOut` (status-dependent optional fields), `CanteenOfflineDataOut` and `DaladalaOfflineDataOut`;
  - `SyncTapIn`: the envelope (`client_id`, `seq`, `tapped_at`, `snapshot_issued_at`, extra fields allowed);
  - per-tap contents, validated one tap at a time by the service: `CanteenTapContent` (items 1–20 lines, `qty` 1–20, `unit_price` 1..`settings.max_amount`) and `DaladalaTapContent` (`fare >= 0`, and a validator that `fare == 0` ⇔ `pass_id` is set);
  - `SyncIn`: `queue_length >= 0`, taps 0–100, a validator that seqs are strictly increasing and `queue_length >= len(taps)`;
  - `SyncResultOut`, `SyncOut`, `OfflineLimitsIn/Out`, `CardOfflineLimitsIn/Out`, `DeviceSyncOut`;
  - `ExceptionOut`, `ExceptionPage`, `ReviewIn` (note 1–300), `RejectionOut`, `RejectionPage` and `NegativeBalanceOut`.
- [X] T010 Create `backend/app/services/offline.py` with:
  - `get_defaults(session) -> {"MEALS": int, "TRANSIT": int}` and `effective_limit(card, pocket, defaults)`;
  - `@dataclass OfflineTap(seq, tapped_at, snapshot_issued_at, synced_at)`;
  - `effective_time(tap) -> (created_at, suspicious: bool)`, per research R6.1: suspicious when `tapped_at > synced_at + 5 min`, `tapped_at < snapshot_issued_at − 5 min`, or `tapped_at > snapshot_issued_at + 24 h`; then created_at = synced_at.

## Phase 3: User Story 1 - Cashier and conductor keep charging when the connection drops (P1) 🎯 MVP

**Goal**: Taps taken offline are queued durably and posted exactly once on reconnect.
**Independent test**: Spec US1. Three offline sales survive a reload and post once each after reconnecting, and a second sync changes nothing.

### Tests (write first, must fail)

- [X] T011 [P] [US1] `backend/tests/test_sync_canteen.py` (signed calls via `signed()` from `backend/tests/factories.py`):
  - three taps (seq 1–3) post three `MEAL_PURCHASE` entries;
  - each sale has `offline=True`, `device_seq`, `synced_at`, `created_at == tapped_at` and `unit_price` from the tap (even when the menu price changed);
  - results are `POSTED`, in order;
  - `devices.last_sync_at` is set, and `reported_queue_length == queue_length − len(taps)`;
  - an empty sync is accepted as a heartbeat;
  - 422 for unordered seqs, for more than 100 taps, and for `queue_length < len(taps)`;
  - a tap with a bad UID or qty is `REJECTED VALIDATION` while the other taps post;
  - a daladala device gets 401 on the canteen sync.
- [X] T012 [P] [US1] `backend/tests/test_sync_daladala.py`:
  - paid rides post `FARE_PAYMENT` with the terminal's `fare` and `route_id`, and are marked offline;
  - a pass ride (`fare=0`, `pass_id`) posts no entry and links the pass;
  - the tap day (not the sync day) is used: a tap at 23:59 synced at 00:05 counts towards the earlier day;
  - `fare=0` without `pass_id` is `REJECTED VALIDATION`.
- [X] T013 [P] [US1] `backend/tests/test_sync_idempotency.py`:
  - the same batch twice gives `DUPLICATE` with the same ids, and no new entries;
  - the same batch from two threads charges once;
  - a sale first posted online with `Idempotency-Key = client_id`, then synced, gives `DUPLICATE`;
  - the same client_id with different card or items gives `REJECTED IDEMPOTENCY_CONFLICT`;
  - a revoked device's sync gets 401 and changes nothing;
  - the trial balance is 0 after all of them.

### Implementation

- [X] T014 [US1] Refactor `charge` in `backend/app/services/canteen.py` to take `offline: OfflineTap | None = None` and `prices: dict[uuid, int] | None`:
  - when offline, `now = effective created_at` (T010);
  - item lookup accepts inactive items of the same canteen;
  - `unit_price` comes from `prices`;
  - `post_entry(allow_negative=True)`;
  - set `offline`, `device_seq`, `synced_at` and `device_tapped_at` (only when the time was replaced);
  - return the violations list (empty for now) with the sale.

  Keep the online signature and behaviour unchanged; the existing canteen tests stay green.
- [X] T015 [US1] Refactor `ride` in `backend/app/services/transit.py` the same way:
  - offline taps take `route_id`, `fare` and `pass_id`;
  - load the route by id (not the vehicle's current route), with `STAGE_INVALID` for an unknown route or stage;
  - quote only to validate the stages and get `stages`;
  - charge `fare` from the tap;
  - `pass_id` must be the student's pass on that route (`PASS_UNKNOWN` otherwise).

  The existing daladala tests stay green.
- [X] T016 [US1] In `backend/app/services/offline.py`, implement `sync_canteen(session, device, body, now)` and `sync_daladala(...)`:
  - loop over the taps in order;
  - per tap: check `SyncRejection` for (device, client_id) first and return the stored rejection; otherwise call `charge`/`ride` with `offline=OfflineTap(...)`;
  - map replays to `DUPLICATE` (with stored exception codes), new posts to `POSTED` or `POSTED_WITH_EXCEPTION`, and the rejection `DomainError` codes (`CARD_UNKNOWN`, `ITEM_UNAVAILABLE`, `STAGE_INVALID`, `PASS_UNKNOWN`, `VALIDATION`, `IDEMPOTENCY_CONFLICT`) to a stored `SyncRejection` (insert ON CONFLICT DO NOTHING) and `REJECTED`;
  - any other exception is re-raised;
  - finally set `last_sync_at` and `reported_queue_length`, and commit.
- [X] T017 [US1] Add `POST /terminal/canteen/sync` to `backend/app/api/terminal_canteen.py` and `POST /terminal/daladala/sync` to `backend/app/api/terminal_daladala.py`, using `CanteenDevice` / `DaladalaDevice` and returning `SyncOut`. Make T011–T013 pass.
- [X] T018 [P] [US1] Frontend types in `frontend/src/lib/offline/types.ts`: `CanteenSnapshot`, `DaladalaSnapshot`, `SnapshotCard`, `StoredSnapshot {data, fetched_at_local}`, `JournalTap` (fields from data-model.md, "Terminal-side records"), `SyncResult` and `SyncResponse`.
- [X] T019 [US1] `frontend/src/lib/offline/idb.ts`: a promise wrapper over IndexedDB with database `kadi-terminal` v1, stores `meta` (out-of-line keys) and `journal` (keyPath `client_id`, index `by_kind_seq` on `[kind, seq]`, index `by_state` on `state`), plus `tx(stores, mode, fn)`.
- [X] T020 [US1] `frontend/src/lib/offline/store.ts`:
  - `loadSnapshot(kind)` / `saveSnapshot(kind, data)`: saving also sets `seq:<kind> = max(current, data.last_seq)`;
  - `enqueue(kind, tap)`: in ONE readwrite transaction over `meta` and `journal`, read `seq:<kind>`, add 1, write it, and add the QUEUED journal row with that seq;
  - `recordOnline(kind, tap)`: a DONE row with seq null and `done_at_local = now`;
  - `queued(kind)`: ordered by seq;
  - `markResults(kind, results)`: DONE or REJECTED, with `done_at_local`;
  - `journalSince(kind)`;
  - `prune()`: DONE/REJECTED rows older than 2 days;
  - a change event for subscribers.
- [X] T021 [US1] Add `offlineData` and `sync` calls to `terminalApi` and `daladalaApi` in `frontend/src/lib/terminal.ts`. Then `frontend/src/lib/offline/sync.ts`: `runCycle(kind, device)` is single-flight per kind. It sends the queued taps in batches of 100, ordered by seq, with `queue_length` = total queued; applies the results; stops on the first network error; and, when the queue is empty or after the last batch, fetches and saves the snapshot. It returns `{posted, duplicates, rejected, exceptions, error}`.
- [X] T022 [US1] `frontend/src/lib/use-offline-terminal.ts`: a hook that runs `runCycle` at mount, on the `online` event, every 5 minutes and on demand. It exposes `{snapshot, queuedCount, lastRefreshLocal, lastSync, stale (refresh > 24 h ago), syncNow}`, and calls `prune()` at mount.
- [X] T023 [P] [US1] `frontend/src/components/offline-status.tsx`: a bar with Online/Offline, "refreshed HH:MM", "N waiting", the last sync summary and a "Sync now" button. Labels go in `frontend/src/lib/i18n.ts`, in Swahili and English: offline, waiting, last refresh, sync now, paid (offline), connect to refresh, offline limit reached, card not on this terminal.
- [X] T024 [US1] Canteen terminal `frontend/src/app/terminal/canteen/terminal.tsx`:
  - mount `OfflineStatus`;
  - when offline (or on an `ApiError` with code `NETWORK` from lookup or sell), build the lookup from the snapshot and decide the sale with `decideSale` (T027), keeping the same client sale id;
  - on accept, `enqueue` and show "paid (offline)" with the expected balance;
  - on online success, `recordOnline`;
  - refuse everything when `stale`.
- [X] T025 [US1] Daladala terminal `frontend/src/app/terminal/daladala/terminal.tsx`: the same, with `decideRide` (T027) and the route from the snapshot when offline. The queued tap carries `route_id`, the stages, `fare` and `pass_id`.

## Phase 4: User Story 2 - Offline taps stay within safe limits (P1)

**Goal**: The terminal applies every rule offline and bounds spending by the offline limit and the 24 h window.
**Independent test**: Spec US2. Limit 1,000 with balance 500: 1,500 is accepted and the next 100 is refused. A blocked card is refused. A stale snapshot refuses everything.

### Tests (write first, must fail)

- [X] T026 [P] [US2] `frontend/src/lib/offline/decide.test.ts` (`node:test` + `node:assert`, importing `./decide.ts`):
  - the limit formula `B − Q − A ≥ −L` at the boundary (equal is accepted, one more is refused);
  - Q counts QUEUED taps, and DONE taps with `done_at_local > fetched_at_local`, but not REJECTED taps or ones done before the fetch;
  - unknown and BLOCKED cards are refused;
  - a disallowed item gives `ITEM_NOT_ALLOWED`;
  - meal outside a session gives `NO_MEAL_SESSION`; a second meal in the same session (snapshot `sessions_used` or a journal tap) gives `MEAL_ALREADY_TAKEN`;
  - daily limit reached;
  - day roll-over resets the snapshot counters;
  - daladala: ride cap, spend cap (not counting pass rides), a pass valid today gives fare 0 with the pass id, an expired pass charges, and the same card within 120 s on this terminal gives `RECENT_TAP`;
  - a snapshot older than 24 h gives `STALE` for every tap;
  - sessions are matched in Africa/Dar_es_Salaam time regardless of the device's zone.
- [X] T027 [P] [US2] Backend `backend/tests/test_offline_snapshot.py`:
  - a canteen snapshot lists only own-school cards, BLOCKED and REPLACED cards as `{uid, status: "BLOCKED"}` only, never allergens, and `disallowed_item_ids` = active items sharing an allergen;
  - balance, `offline_limit` (override over default), `daily_limit`, `spent_today` and `sessions_used` are correct;
  - a daladala snapshot lists all cards, with `rides_today`, `spent_today`, `last_ride_at` (this vehicle, today), the pass on the current route, and route data;
  - `last_seq` is the max of the device's sales, rides and rejections;
  - `devices.last_refresh_at` is set;
  - the query count stays fixed as cards grow (assert ≤ N statements for 5 and for 50 cards).

### Implementation

- [X] T028 [US2] `frontend/src/lib/offline/decide.ts`, a pure module (no imports from React, DOM or IDB):
  - `isStale(stored, nowLocal)`;
  - `darDay(date)` and `darTime(date)` using `Intl.DateTimeFormat` with `timeZone: "Africa/Dar_es_Salaam"`;
  - `unreflected(journal, stored, uid)`;
  - `canteenLookup(...)`;
  - `decideSale(stored, journal, uid, cart, nowLocal) -> {ok: true, total, balanceAfter, sessionCode} | {ok: false, code, extra}`;
  - `rideLookup(...)` and `decideRide(stored, journal, uid, boardingSeq, alightingSeq, nowLocal) -> {ok: true, fare, passId, passValidTo, balanceAfter, stages} | {ok: false, code}`, reusing the band rule from `backend/app/services/fares.py` (stages = |b − a|, highest band for longer rides, FLAT single band).

  Make T026 pass with `npm test`.
- [X] T029 [US2] Implement `canteen_snapshot(session, device, now)` and `daladala_snapshot(session, device, now)` in `backend/app/services/offline.py`, with grouped queries:
  - cards joined to students (school-filtered for canteen);
  - `ledger.balances_for`;
  - spent today per student (sales or rides);
  - sessions used per student today;
  - allergen → item map;
  - rides today and spend per student;
  - last ride per card on the vehicle today;
  - passes on the route valid today or later.

  Set `last_refresh_at` and commit.
- [X] T030 [US2] Add `GET /terminal/canteen/offline-data` and `GET /terminal/daladala/offline-data`. Make T027 pass.

## Phase 5: User Story 3 - The server posts synced taps truthfully and flags breaches (P1)

**Goal**: Synced taps that break server rules are posted and flagged; only unrecordable taps are rejected.
**Independent test**: Spec US3. Two offline terminals overspend: both post, with an `OFFLINE_LIMIT_EXCEEDED` exception. A tap of a card blocked after the refresh posts with `CARD_BLOCKED`.

### Tests (write first, must fail)

- [X] T031 [P] [US3] `backend/tests/test_offline_exceptions.py`:
  - each exception code is produced by its scenario:
    - `CARD_BLOCKED`: blocked and replaced cards;
    - `WRONG_SCHOOL`;
    - `ITEM_NOT_ALLOWED`;
    - `NO_MEAL_SESSION` (tap time outside sessions);
    - `MEAL_ALREADY_TAKEN`;
    - `DAILY_LIMIT_EXCEEDED` (canteen limit, ride cap, spend cap);
    - `RECENT_TAP`;
    - `PASS_INVALID` (the pass does not cover the tap day);
    - `OFFLINE_LIMIT_EXCEEDED` (two devices, Meals 1,500, limit 0, 1,000 each: both post, Meals −500, the second flagged);
    - `CLOCK_SUSPICIOUS` (tap > sync + 5 min, tap < snapshot − 5 min, tap > snapshot + 24 h; created_at = sync time and device_tapped_at kept);
  - several codes on one tap are all listed;
  - exactly one `offline_exceptions` row per flagged sale or ride, with its `student_id`;
  - rejections: `CARD_UNKNOWN`, an item of another canteen (`ITEM_UNAVAILABLE`), an unknown route or stage (`STAGE_INVALID`), a pass of another student or route (`PASS_UNKNOWN`). Each stores one `sync_rejections` row with its payload, and re-sending returns the same `REJECTED` without a second row.

### Implementation

- [X] T032 [US3] In `backend/app/services/canteen.py`, split `check_rules` into `sale_violations(session, *, student, lines, total, current, now) -> list[DomainError]`, in the existing order. `check_rules` raises the first, so online is unchanged. Also return `WRONG_SCHOOL` and `CARD_BLOCKED` as violations in offline mode: resolve the card by UID with any status, and keep `CARD_UNKNOWN` as a rejection.
- [X] T033 [US3] In `backend/app/services/transit.py`, split `check_ride_rules` into `ride_violations(...)`, adding the recent-tap and card-status checks for offline mode. For an offline pass ride, the pass validity on the tap day gives `PASS_INVALID` (still posted with `fare=0` and that `pass_id`).
- [X] T034 [US3] In the offline branches of `charge` and `ride`:
  - collect the violations;
  - add `CLOCK_SUSPICIOUS` from T010;
  - after `post_entry`, compute the pocket balance and add `OFFLINE_LIMIT_EXCEEDED` if it is below `−effective_limit(card, pocket)`;
  - insert the `OfflineException` in the same transaction when the list is non-empty.

  Make T031 pass.

## Phase 6: User Story 4 - Negative balances are visible and repaid first (P2)

**Goal**: Debts are visible to guardians and admins, block online spending, and are repaid by top-ups.
**Independent test**: Spec US4.

### Tests (write first, must fail)

- [X] T035 [P] [US4] `backend/tests/test_negative_balance.py`:
  - after an offline sale takes Meals to −700: the online canteen sale, the online ride (Transit negative case), the pass purchase and the transfer are refused with `INSUFFICIENT_FUNDS`;
  - a webhook top-up of 2,000 gives 1,300;
  - the guardian student endpoint and the admin balances show −700;
  - `GET /admin/students/negative-balances` lists the student, most owed first, and drops them after the top-up.

### Implementation

- [X] T036 [US4] `negative_balances(session)` in `backend/app/services/offline.py` (grouped balance query, HAVING min < 0), and the route `GET /admin/students/negative-balances` in the new `backend/app/api/offline_admin.py`, registered in `backend/app/main.py`. Make T035 pass.
- [X] T037 [P] [US4] Frontend: a shared formatter in `frontend/src/lib/format.ts` that renders a negative TZS amount as "−700 TZS (owed / deni)". Use it in `frontend/src/app/guardian/students/[id]/student-view.tsx`, `frontend/src/app/guardian/page.tsx` and `frontend/src/app/admin/students/[id]/student-view.tsx`.

## Phase 7: User Story 5 - Administrator sets offline limits and watches terminal sync (P2)

**Goal**: Admins manage limits and see sync health, gaps, rejections and exceptions.
**Independent test**: Spec US5.

### Tests (write first, must fail)

- [X] T038 [P] [US5] `backend/tests/test_offline_limits.py`:
  - GET/PUT defaults: 422 for negative or above max_amount;
  - PUT a card override, and clear it with null;
  - the snapshot reflects the new values;
  - 404 for an unknown card.
- [X] T039 [P] [US5] `backend/tests/test_device_sync_status.py`:
  - seqs 1, 2 and 4 (one of them rejected) give `max_seq` 4, `gaps` [3] and `gap_count` 1;
  - `rejected_count` and `open_exceptions` are right;
  - `lagging` is true when `reported_queue_length > 0` and the last sync is > 24 h old (patch the time), and false otherwise;
  - `gaps` is capped at 50 with the full `gap_count`;
  - the `kind` filter works;
  - exceptions are listed newest first and filter by device, day and status;
  - review sets `note` and `reviewed_at`, and a second review gets 409 `ALREADY_REVIEWED`;
  - the rejections list works.

### Implementation

- [X] T040 [US5] Service functions in `backend/app/services/offline.py`: `set_defaults`, `set_card_limits`, `device_sync_status(kind)` (union of seqs, `generate_series` gaps), `list_exceptions`, `review_exception` (row lock) and `list_rejections`. Add the routes from contracts/api.md to `backend/app/api/offline_admin.py`. Add the offline fields to the admin sale and ride views (`sale_view` in `backend/app/services/canteen.py`, `ride_admin_view` in `backend/app/services/transit.py`) and their schemas, and the offline limit fields to the card schema in `backend/app/schemas/cards.py`. Make T038–T039 pass.
- [X] T041 [US5] Admin API client: `offlineLimits`, `setOfflineLimits`, `setCardOfflineLimits`, `deviceSync`, `exceptions`, `reviewException`, `rejections` and `negativeBalances` in `frontend/src/lib/api.ts`.
- [X] T042 [US5] `frontend/src/app/admin/terminals/page.tsx`, with sections:
  - default limits form;
  - device sync table (lagging highlighted, gaps shown);
  - exceptions (Open/Reviewed tabs, review with note, link to the sale or ride);
  - rejections;
  - negative balances.

  Add a "Terminals" link in `frontend/src/app/admin/layout.tsx`.
- [X] T043 [P] [US5] On `frontend/src/app/admin/students/[id]/student-view.tsx`, add a per-card offline limit override (Meals/Transit; empty = default). Add an "offline" badge to the sales list in `frontend/src/app/admin/sales/page.tsx` and the rides list in `frontend/src/app/admin/rides/page.tsx`.

## Phase 8: Polish & Cross-Cutting

- [X] T044 Mark Principle IV delivered:
  - update `README.md` (phase 5 ✅, demo link) and the terminal hints that say "online only" in `frontend/src/app/terminal/canteen/terminal.tsx` and `frontend/src/app/terminal/daladala/terminal.tsx`;
  - remove the online-only notes from `frontend/src/lib/i18n.ts`.
- [X] T045 Run all checks: `uv run pytest` (all green), `npm test`, `npx next typegen && npx tsc --noEmit`, `npm run lint`, and the DART/BRT grep (`git grep --untracked`).
- [X] T046 Run quickstart.md demos 1–4 against the local stack (API 8010, frontend 3010 with CORS_ORIGINS) and fix any difference.

## Dependencies

- Setup (T001–T002) → Foundational (T003–T010) → stories.
- US1 server (T011–T017) needs Foundational. US1 terminal (T024–T025) needs T028 (`decide.ts`) from US2, and the snapshot endpoints T029–T030. Build order: T011–T017 → T026–T030 → T018–T025.
- US3 (T031–T034) needs the US1 server path (T014–T016).
- US4 (T035–T037) needs `allow_negative` (T004) and the offline sale path (T014).
- US5 (T038–T043) needs the US1 and US3 tables and paths.
- Polish comes last.

## Parallel examples

- T011, T012 and T013 (test files) together; then T014 and T015 (different services).
- T026 (frontend tests) alongside T027 (backend snapshot tests).
- T037, T043 and T023 (separate frontend files).

## Implementation strategy

1. MVP: Foundational, then US1 server sync, then US2 snapshot and `decide.ts`, then the US1 terminals. Offline taps then queue and post exactly once.
2. Add US3 exceptions and rejections. This is the point where offline mode is safe for real service.
3. Add US4 debt visibility and US5 admin monitoring.
4. Polish, run the demo, and hand the commit to the owner.
