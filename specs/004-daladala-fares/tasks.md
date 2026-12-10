# Tasks: Daladala Fares

**Input**: Design documents from `specs/004-daladala-fares/`
**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/api.md, quickstart.md

**Tests**: Constitution Principle VI requires test-first for money and fares. In each phase the test tasks come before the implementation, and they must fail first. Backend tests run against the real Postgres `kadi_test`. The fare engine tests are pure and need no database.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[USn]**: the user story from spec.md

## Phase 1: Setup

- [X] T001 Add error codes to `STATUS_BY_CODE` in `backend/app/ledger/errors.py`: `STAGE_INVALID` 422, `NO_ROUTE` 409, `RECENT_TAP` 409, `PASS_ACTIVE` 409 and `NO_PASS_PRICE` 409.
- [X] T002 [P] Create `backend/app/services/clock.py` and move `clock()` (returns `datetime.now(DAR)`) and `today_bounds(now)` into it from `backend/app/services/canteen.py`.
  - `canteen.py` imports both names with `from app.services.clock import clock, today_bounds`, so the module-level name `app.services.canteen.clock`, which `backend/tests/test_canteen_rules.py` monkeypatches, still governs canteen calls.
  - `transit.py` (T011) does the same, so tests patch `app.services.transit.clock`.
  - Run the canteen tests: they stay green.
- [X] T003 [P] Add `resolve_active_card(session, uid) -> tuple[Card, Student]` to `backend/app/services/cards.py`. It normalises the UID with `normalise_uid`, gives `CARD_UNKNOWN` ("Card not recognised") when the card is missing and `CARD_BLOCKED` ("This card is blocked") when the status is not ACTIVE. Rewrite `resolve_card` in `backend/app/services/canteen.py` to call it and keep only the `WRONG_SCHOOL` check. The canteen tests stay green.

## Phase 2: Foundational (blocks all stories)

- [X] T004 Add `FARE_PAYMENT = "FARE_PAYMENT"` and `PASS_PURCHASE = "PASS_PURCHASE"` to `ENTRY_TYPES` and to `ck_journal_entries_type` in `backend/app/models/ledger.py`.
- [X] T005 Create `backend/app/models/transit.py` and export its models from `backend/app/models/__init__.py`. Constants: `SACCO`, `OWNER`, `FLAT`, `STAGE`, `DALADALA_DEVICE = "DALADALA"`; reuse `POSTED` and `VOIDED`. The constraints, verbatim from data-model.md:
  - `Operator`: name 1–200 characters, unique; kind CHECK `kind IN ('SACCO','OWNER')`; created_at.
  - `Conductor`: operator_id FK not null; name 1–200 characters; phone (normalised `+255XXXXXXXXX`), unique (operator_id, phone); created_at.
  - `Route`:
    - operator_id FK not null;
    - latra_code CHECK `latra_code ~ '^[A-Z0-9-]{1,20}$'`, unique (operator_id, latra_code);
    - origin and destination 1–100 characters;
    - fare_kind nullable, CHECK `fare_kind IN ('FLAT','STAGE')`;
    - pass_price BIGINT nullable, CHECK `> 0` when set;
    - active default true; created_at and updated_at;
    - relationships `stages` (ordered by seq) and `bands` (ordered by stages).
  - `RouteStage`: route_id FK not null, indexed; seq CHECK `seq >= 1`, unique (route_id, seq); name 1–100 characters, unique (route_id, name).
  - `FareBand`: PK (route_id, stages); stages CHECK `stages >= 1`; adult_fare BIGINT CHECK `> 0`; student_fare BIGINT CHECK `> 0` and CHECK `student_fare <= adult_fare`.
  - `Vehicle`:
    - operator_id FK not null;
    - plate CHECK `plate ~ '^[A-Z0-9]{4,10}$'`, unique;
    - route_id FK nullable; conductor_id FK nullable, with a partial unique index `uq_vehicles_conductor` WHERE conductor_id IS NOT NULL;
    - active default true; created_at.
  - `TransitPass`:
    - student_id, route_id and operator_id FKs, not null;
    - valid_from date; valid_to date with CHECK `valid_to = valid_from + 6`;
    - price BIGINT CHECK `> 0`;
    - journal_entry_id FK not null unique; created_at;
    - index (student_id, route_id, valid_from).
  - `Ride`:
    - device_id, vehicle_id, route_id, operator_id, student_id and card_id FKs, all not null; conductor_id FK nullable;
    - client_ride_id uuid, `uq_rides_device_client` unique (device_id, client_ride_id); request_hash (64);
    - snapshots route_code, boarding_stage, alighting_stage (nullable) and stages (CHECK `stages >= 1`);
    - fare BIGINT CHECK `fare >= 0`;
    - pass_id FK nullable, with CHECK `(pass_id IS NOT NULL) = (fare = 0)`;
    - status CHECK `status IN ('POSTED','VOIDED')`, default POSTED;
    - journal_entry_id FK nullable unique, with CHECK `(fare > 0) = (journal_entry_id IS NOT NULL)`;
    - void_key (100) nullable, with CHECK `(status = 'VOIDED') = (void_key IS NOT NULL)`;
    - void_entry_id FK nullable unique, with CHECK `void_entry_id IS NULL OR status = 'VOIDED'`;
    - void_reason ≤ 300 characters; created_at and voided_at;
    - indexes (student_id, created_at), (card_id, vehicle_id, created_at) and (operator_id, created_at).

  Also change these existing models:
  - In `backend/app/models/canteen.py`, `Device`: `ck_devices_kind` becomes `kind IN ('CANTEEN','DALADALA')`; add `vehicle_id` FK vehicles, nullable, with `ck_devices_vehicle`: `kind <> 'DALADALA' OR vehicle_id IS NOT NULL`.
  - In `backend/app/models/people.py`, `Student`: add `transit_daily_ride_cap` INTEGER, nullable, CHECK `> 0` when set; and `transit_daily_spend_cap` BIGINT, nullable, CHECK `> 0` when set.
- [X] T006 Write the migration `backend/migrations/versions/0004_daladala.py` (revision "0004", down_revision "0003"). It:
  - replaces `ck_journal_entries_type` and `ck_devices_kind`;
  - adds `devices.vehicle_id` with `ck_devices_vehicle` and the two student cap columns with their checks;
  - creates the 8 tables with their constraints and indexes, in FK order (operators, conductors, routes, route_stages, fare_bands, vehicles, transit_passes, rides);
  - has a full downgrade, which refuses (raises with a clear message) if any DALADALA device or FARE_PAYMENT/PASS_PURCHASE journal entry exists, because the ledger is append-only; otherwise it drops everything in reverse order.

  Check it on the dev database with `uv run alembic upgrade head`, then `uv run alembic downgrade -1`, then upgrade again.
- [X] T007 Add `rides, transit_passes, fare_bands, route_stages, vehicles, routes, conductors, operators, ` to the front of `TABLES` in `backend/tests/conftest.py`.
- [X] T008 Write `backend/tests/test_device_kind.py` (test first). It covers:
  - a DALADALA device correctly signing `GET /terminal/canteen/menu` gets 401 `DEVICE_UNAUTHORISED`;
  - a CANTEEN device correctly signing `GET /terminal/daladala/route` gets 401;
  - each kind gets 200 on its own route.

  It uses the `signed()` factory from `backend/tests/factories.py`.
- [X] T009 In `backend/app/api/deps.py`, add `device_of_kind(kind)`. It returns an async dependency that runs the existing `current_device` and then raises `DomainError("DEVICE_UNAUTHORISED", "Device not authorised")` when `device.kind != kind`. Add the aliases `CanteenDevice` and `DaladalaDevice`.
  - Switch every route in `backend/app/api/terminal_canteen.py` to `CanteenDevice`.
  - Create `backend/app/api/terminal_daladala.py` with a stub `GET /terminal/daladala/route` (depends on `DaladalaDevice`) that returns `{"device": …, "vehicle": …, "route": null}`, and register it in `backend/app/main.py`. T016 completes it.
- [X] T010 Create `backend/app/schemas/transit.py` with Pydantic models for every shape in contracts/api.md:
  - `OperatorIn/Out` (kind `Literal["SACCO","OWNER"]`), `OperatorDetail`, `ConductorIn/Out` (phone `PhoneNumber`);
  - `VehicleIn` (plate normalised: upper case, spaces removed, then matching `^[A-Z0-9]{4,10}$`), `VehicleOut`, `VehiclePatch`;
  - `BandIn` (stages ≥ 1, fares `Amount`, student ≤ adult), `FareIn` (kind `Literal["FLAT","STAGE"]`; bands run 1..N with no gaps; FLAT has exactly one band);
  - `StagesIn` (2–40 names, each stripped to 1–100 characters, unique case-insensitively);
  - `RouteIn` (latra_code upper-cased, matching `^[A-Z0-9-]{1,20}$`; origin and destination 1–100 characters; stages; optional fare; optional `pass_price: Amount | None`), `RouteOut`, `RouteSummary`, `PassPriceIn`, `RoutePatch`;
  - `DeviceIn` (reuse it from `app/schemas/canteen.py`, and give `DeviceOut` `kind` and `vehicle_id`), `DeviceRegistered`;
  - `TerminalRouteOut` (no adult fares), `LookupIn` (`card_uid: NfcUid`, `boarding_seq ≥ 1`, `alighting_seq ≥ 1 | None`), `LookupOut`, `RideIn` (same fields as `LookupIn`), `RideOut`, `RideAdminOut`, `RidePage`, `VoidIn` (reuse it from canteen);
  - `CapsIn` (`daily_ride_cap: int 1–50 | None`, strict int; `daily_spend_cap: Amount | None`), `CapsOut`, `PassIn` (`route_id`), `PassOut`, `TransitOverview`.

  Put the band rules in a plain function `validate_bands(kind, bands)` in `backend/app/services/fares.py`, raising `DomainError("VALIDATION", …)`, so the service and the schema share it.
- [X] T011 Create `backend/app/services/transit.py` (it imports `clock` and `today_bounds` from `app/services/clock.py` and has an `_now(now)` helper) with the admin basics:
  - `create_operator`, where a duplicate name gives `DUPLICATE`;
  - `create_conductor`;
  - `create_vehicle`, where a duplicate plate gives `DUPLICATE`;
  - `create_route`, which creates stages seq 1..N and the optional fare in one transaction, with a duplicate code giving `DUPLICATE`;
  - `set_fare(route, kind, bands)`, which replaces the bands;
  - `update_vehicle`: a route or conductor of another operator gives `VALIDATION`, and a conductor on another vehicle gives `DUPLICATE`, from `uq_vehicles_conductor`;
  - `register_vehicle_device(vehicle_id, label)`, which returns `(device, derive_secret(device.id))` with kind DALADALA.

  Create `backend/app/api/transit_admin.py` with `POST /admin/operators`, `POST /admin/operators/{id}/conductors`, `POST /admin/operators/{id}/vehicles`, `POST /admin/operators/{id}/routes`, `PATCH /admin/vehicles/{id}` and `POST /admin/vehicles/{id}/devices`, and register the router in `backend/app/main.py`.
- [X] T012 Extend `backend/tests/factories.py` with:
  - `make_operator(client, name="Demo SACCO")`;
  - `make_conductor(client, operator)`;
  - `make_route(client, operator, code="R-101", stages=("Kimara","Ubungo","Magomeni","Posta"), kind="STAGE", bands=((1,400,200),(2,600,300),(3,800,400)), pass_price=None)`;
  - `make_vehicle(client, operator, plate="T123ABC", route=None, conductor=None)`;
  - `register_vehicle_device(client, vehicle) -> {"id","secret"}`;
  - `transit_setup(client, transit=10_000)`, which returns school, guardian, student (Transit credited through the existing dev credit), card, operator, conductor, route, vehicle and device.

**Checkpoint**: `uv run pytest tests/test_device_kind.py` passes, and all earlier suites stay green.

## Phase 3: User Story 1 - Conductor collects a student fare with a card tap (P1) 🎯 MVP

**Goal**: A signed daladala terminal charges the Transit pocket once for a ride between two stages.
**Independent test**: With Transit at 10,000, a ride from stage 1 to stage 3 leaves Transit at 9,700 and Meals unchanged. There is one `FARE_PAYMENT` statement line, and the trial balance is 0.

- [X] T013 [P] [US1] Write `backend/tests/test_daladala_rides.py` (test first). It covers:
  - a happy ride 1→3 gives 201 with the RideOut shape: `fare` 300, `stages` 2, `paid_with` "FARE", `transit_balance_after` 9,700, and Meals unchanged;
  - the statement line is `FARE_PAYMENT` −300 with description "Daladala R-101: Kimara → Magomeni", OPERATOR_PAYABLE is +300, and the trial balance is 0;
  - reverse direction 3→1 also costs 300;
  - Transit 100 gives 409 `INSUFFICIENT_FUNDS`, no ride row, and Meals unused even when funded;
  - an unknown card gives 404 `CARD_UNKNOWN`; a blocked card, or a replaced card after `replace`, gives 409 `CARD_BLOCKED`;
  - a card of a student at another school is accepted;
  - boarding 0 or 5, the same stage twice, or a missing destination on a STAGE route gives 422 (`STAGE_INVALID` or `VALIDATION`);
  - a vehicle with no route, an inactive vehicle, an inactive route, or a route with no fare gives 409 `NO_ROUTE`;
  - the same Idempotency-Key and body gives 200 `replayed: true` and one charge; the same key with another body gives 409 `IDEMPOTENCY_CONFLICT`; a missing or non-UUID key gives 422;
  - the same client_ride_id from two devices on two vehicles gives two rides;
  - the same card on the same vehicle again at +60 s gives 409 `RECENT_TAP` with `ride_id`; at +121 s it is allowed (monkeypatch `app.services.transit.clock`);
  - the same card on another vehicle at +60 s is allowed.
- [X] T014 [P] [US1] Write `backend/tests/test_daladala_lookup.py` (test first). It covers:
  - `GET /terminal/daladala/route` returns the vehicle plate, operator, conductor name, route with stages in seq order, and bands with `student_fare` only; the JSON has no `adult_fare` key;
  - `route` is null when there is no route;
  - `POST /terminal/daladala/lookup` returns `first_name` (first token only), `transit_balance`, `stages`, `fare`, `pass_valid_to` null, `rides_today`, `rides_remaining_today` null, `spend_remaining_today` null and `recent_tap`;
  - the JSON has none of the keys `class_name`, `school`, `meals_balance`, `full_name` or `guardians`;
  - unknown and blocked cards and bad stages get the same codes as a ride.
- [X] T015 [US1] Implement the terminal service in `backend/app/services/transit.py`:
  - `load_vehicle_route(session, device)`: vehicle, route, stages and bands, or `NO_ROUTE`;
  - `route_view(session, device, now)`;
  - `lookup(session, device, uid, boarding_seq, alighting_seq, now)`;
  - `ride(session, *, device, card_uid, boarding_seq, alighting_seq, client_ride_id, now) -> (Ride, replayed)`, following research R4 steps 1–12:
    1. `request_hash` = sha256 of canonical JSON `{card_uid normalised, boarding_seq, alighting_seq}`;
    2. replay check;
    3. route and quote;
    4. `resolve_active_card`;
    5. `SELECT students … FOR UPDATE` with `populate_existing`, then re-check the replay;
    6. recent tap over 120 s, from POSTED rides by `card_id` and `vehicle_id`;
    7. call `check_ride_rules(...)`, which returns `(fare, pass)`. In this phase it is a stub that returns the quoted fare and no pass, and US2/US4 fill it in;
    8. when fare > 0, `post_entry(commit=False)` with key `fare:<device_id>:<client_ride_id>`, type `FARE_PAYMENT`, postings `[(transit, -fare), (operator_payable, +fare)]`, and a payload of device, client_ride_id, student, route, seqs and fare;
    9. insert the `Ride` with the snapshots and the vehicle's current conductor, then commit;
    10. on an IntegrityError against `uq_rides_device_client` or `rides.journal_entry_id`, roll back and return the winner (hash checked).

  Also add `transit_balance_after(session, ride)`. Here `fares.quote` may be a minimal version (stages = |a−b|, the band clamped to the top). T023 completes and fully tests it.
- [X] T016 [US1] Complete `backend/app/api/terminal_daladala.py` with `GET /terminal/daladala/route`, `POST /terminal/daladala/lookup` and `POST /terminal/daladala/rides`, all using `DaladalaDevice`. Rides need an `IdempotencyKey` that is a UUID (else 422) and return 201, or 200 on a replay.
- [X] T017 [P] [US1] Build the conductor terminal UI. `frontend/src/app/terminal/daladala/page.tsx` is a server shell with a Suspense boundary. `frontend/src/app/terminal/daladala/terminal.tsx` is a client component that reuses `loadDevice`, `saveDevice`, `forgetDevice`, `signedFetch`, `nfcSupported`, `scanCardOnce` and `newSaleId` from `frontend/src/lib/terminal.ts`. It has:
  - a setup form when no device is saved;
  - a header with the plate, route code, origin → destination and conductor;
  - "no route assigned" when `route` is null;
  - boarding and destination stage pickers, as large buttons in stage order, with the destination optional on FLAT;
  - the quoted student fare;
  - **Tap card** (Web NFC) and **Simulate tap**;
  - a lookup preview (first name, Transit balance, fare, pass), then **Charge**. The client_ride_id is created once per confirmed ride and reused on retry;
  - a result screen showing paid with the new balance, pass with its end date, or the refusal message;
  - an offline banner, with charging disabled;
  - "forget device".

  If `lib/terminal.ts` stores one device under `kadi.terminal`, give it a key parameter, so canteen and daladala credentials can live side by side (`kadi.terminal.canteen` and `kadi.terminal.daladala`). Migrate the old key once on load.
- [X] T018 [P] [US1] Add sw/en labels to `frontend/src/lib/i18n.ts` for the daladala terminal strings and the codes `STAGE_INVALID`, `NO_ROUTE`, `RECENT_TAP`, `PASS_ACTIVE`, `NO_PASS_PRICE`, and `DAILY_LIMIT_EXCEEDED` with its rides and spend variants.

- [X] T019 [US1] Add a terminal launcher, `frontend/src/app/terminal/page.tsx`, a client page with a Suspense boundary. It offers **Canteen** and **Daladala**, remembers the last choice in localStorage `kadi.terminal.kind`, and redirects straight to `/terminal/canteen` or `/terminal/daladala` when a choice is saved; a "switch terminal" link on both terminals clears it. In `frontend/src/app/manifest.ts`, set `start_url: "/terminal"` and the description "Kadi Moja terminal", so the installed app opens either terminal (FR-024).

**Checkpoint**: US1 tests pass. A desktop simulate-tap ride works against the API.

## Phase 4: User Story 2 - The fare engine computes the right student fare (P1)

**Goal**: The fare is exact for every stage pair, and the guardian's caps are enforced safely under concurrency.
**Independent test**: `uv run pytest tests/test_fare_engine.py -v` covers every ordered stage pair. Quickstart step 9 also shows a cap refusal.

- [X] T020 [P] [US2] Write `backend/tests/test_fare_engine.py` (test first). It is pure: it calls `fares.quote` and `validate_bands` directly, with no `client` or database session. The autouse table-cleaning fixture in `conftest.py` still runs, which is harmless. It covers:
  - for routes of 2, 4 and 7 stages with STAGE bands, every ordered pair (a, b) with a ≠ b gives `stages == |a−b|` and the band fare for `min(|a−b|, max band)`, in both directions;
  - bands shorter than the route are clamped to the top band;
  - FLAT gives the same fare for any pair and for `alighting_seq=None`;
  - a ≠ b on FLAT when the destination is given;
  - the same stage, a seq of 0, a seq above the stage count, or a missing destination on STAGE gives `STAGE_INVALID`;
  - `validate_bands` rejects gaps (1, 3), a start other than 1, FLAT with 2 bands, an empty list, and student > adult; it accepts equal fares.
- [X] T021 [P] [US2] Write `backend/tests/test_daladala_rules.py` (test first). It uses a fixed `now` (monkeypatch) and sets caps directly in the database, so it does not depend on US4. It covers:
  - ride cap 2: the third ride today gives `DAILY_LIMIT_EXCEEDED` with `cap` "RIDES" and `remaining_today` 0;
  - spend cap 500: rides of 300 then 300 → the second is refused with `cap` "SPEND" and `remaining_today` 200;
  - both caps set, where the stricter one bites; neither set means unlimited;
  - a VOIDED ride (set in the database) does not count;
  - yesterday's rides do not count (by Dar day);
  - lookup reflects `rides_today`, `rides_remaining_today` and `spend_remaining_today`.

  A pass ride counting towards rides but not spend is covered in T029.
- [X] T022 [P] [US2] Write `backend/tests/test_daladala_concurrency.py` (test first, threads and a barrier as in `backend/tests/test_canteen_concurrency.py`). Two vehicles with their own devices charge one student at once:
  - ride cap 1: exactly one succeeds;
  - spend cap 400 with two 300 rides: exactly one succeeds;
  - Transit 300 with two 300 rides: exactly one succeeds and the other gets `INSUFFICIENT_FUNDS`;
  - the same client_ride_id sent concurrently from one device gives one charge.

  After each case the trial balance is 0 and Transit is never negative.
- [X] T023 [US2] Complete `backend/app/services/fares.py`: `Quote` (a dataclass with stages, student_fare and adult_fare), `quote(fare_kind, bands, stage_count, boarding_seq, alighting_seq)` per research R1, and `validate_bands`. Fill in `check_ride_rules` in `backend/app/services/transit.py` with:
  - `rides_today(student_id, now)`: count of today's POSTED rides;
  - `spent_today(student_id, now)`: sum of today's POSTED ride fares;
  - the ride cap, then the spend cap (paid rides only), raising `DomainError("DAILY_LIMIT_EXCEEDED", …, extra={"cap": …, "remaining_today": …})`.

  All checks run after the student lock. Use the same helpers in `lookup`.
- [X] T024 [US2] In `frontend/src/app/terminal/daladala/terminal.tsx`, show cap refusals with the cap kind and the remaining amount, show `RECENT_TAP` as "already paid" with the earlier ride, and show the rides left today in the preview.

**Checkpoint**: US1 and US2 tests pass, including the fare matrix and the concurrency tests.

## Phase 5: User Story 3 - Administrator sets up operators, vehicles, routes and fares (P2)

**Goal**: The whole network set-up and the device life cycle are done from the admin UI.
**Independent test**: Create an operator, a vehicle, a 3-stage FLAT route and a device, and the terminal shows the route. Revoke the device, and the next request gets 401.

- [X] T025 [P] [US3] Write `backend/tests/test_transit_admin.py` (test first). It covers:
  - operators: create, list and detail (vehicles, conductors, routes, devices); a duplicate name gives 409;
  - conductors: create; a bad phone gives 422; a duplicate phone in the operator gives 409;
  - vehicles: plate `t 123 abc` is stored as `T123ABC`; `T1` or `T-123` gives 422; a duplicate plate gives 409;
  - routes: create with stages and fare; GET shows stages in order and the bands;
  - route rejections, all 422: 1 stage, 41 stages, duplicate names (case-insensitive), a band gap, FLAT with 2 bands, a fare of 0, −1 or 10.5, and a student fare above the adult fare;
  - a duplicate code in the same operator gives 409, while the same code in another operator is allowed;
  - PUT stages, fare and pass-price replace the values (pass-price `null` clears it), and PATCH route deactivates it;
  - PATCH vehicle with another operator's route or conductor gives 422; one conductor on two vehicles gives 409;
  - device register returns the secret once; `GET /admin/devices?kind=DALADALA` and the operator detail never include a `secret` key;
  - revoke → the terminal gets 401;
  - a fare change applies to the next ride while the earlier ride keeps its fare;
  - moving a vehicle to another route changes `GET /terminal/daladala/route`.
- [X] T026 [US3] Complete the admin service and routes in `backend/app/services/transit.py` and `backend/app/api/transit_admin.py`:
  - `GET /admin/operators` and `GET /admin/operators/{id}`;
  - `GET /admin/routes/{id}` and `PATCH /admin/routes/{id}`;
  - `PUT /admin/routes/{id}/stages`, `PUT /admin/routes/{id}/fare` and `PUT /admin/routes/{id}/pass-price`.

  Add the optional `kind` filter to `GET /admin/devices` in `backend/app/api/canteens_admin.py` (and `list_devices`), and make `DeviceOut` carry `kind` and `vehicle_id`.
- [X] T027 [P] [US3] Add `POST /dev/daladala/seed` to `backend/app/api/dev.py`, dev only. It creates the operator "Demo SACCO", conductor "Juma" (0712000111), vehicle `T123ABC` and route `R-101` (Kimara, Ubungo, Magomeni, Posta; STAGE student 200/300/400 and adult 400/600/800; pass price 5,000). It assigns them and registers a device, and returns `{operator, vehicle, route, device, secret}`. Cover it in `backend/tests/test_transit_admin.py`.
- [X] T028 [US3] Build the admin UI. First move `CopyButton` and the one-time secret panel out of `frontend/src/app/admin/canteens/[id]/canteen-view.tsx` into `frontend/src/components/device-secret.tsx`, and reuse them from there.
  - `frontend/src/app/admin/daladala/page.tsx`: list and create operators.
  - `frontend/src/app/admin/daladala/[id]/page.tsx` + a client view: conductors (add), vehicles (add, assign a route and conductor, activate or deactivate), routes (add with stages, link to the route page) and devices per vehicle (register with the one-time secret, revoke).
  - `frontend/src/app/admin/routes/[id]/page.tsx` + a client view: a stage list editor, a fare editor (FLAT or STAGE bands, with adult and student per band), the pass price and active.

  Add a "Daladala" nav link in `frontend/src/app/admin/layout.tsx`, and i18n labels.

**Checkpoint**: US3 tests pass. The quickstart set-up steps 2–4 work in the UI.

## Phase 6: User Story 4 - Guardian buys a weekly pass from the Transit pocket (P2)

**Goal**: Guardians set transit caps and buy route passes, and pass rides are free.
**Independent test**: Buy a pass on R-101 with Transit 10,000, and Transit is 5,000. A ride on R-101 costs 0. A ride on another route costs the normal fare.

- [X] T029 [P] [US4] Write `backend/tests/test_guardian_transit.py` (test first). It covers:
  - `GET /me/students/{id}/transit` shape: balance, caps, today, passes, recent_rides (at most 20, newest first) and pass_routes (only active routes with a price);
  - PUT transit-caps sets the caps, `null` clears them, and 0, −1, 2.5, or a ride cap of 51 give 422;
  - POST passes gives 201: Transit −5,000, statement `PASS_PURCHASE` −5,000, OPERATOR_PAYABLE +5,000, `valid_to` = `valid_from` + 6, and `valid_from` = today in Dar;
  - the same Idempotency-Key gives 200 and the same pass; the same key with another route gives 409 `IDEMPOTENCY_CONFLICT`;
  - a route without a price gives 409 `NO_PASS_PRICE`; an unknown or inactive route gives 404;
  - a second pass on the same route gives 409 `PASS_ACTIVE`; a pass on another route is allowed;
  - Transit 4,000 gives 409 `INSUFFICIENT_FUNDS`;
  - with a pass, a terminal ride gives `fare` 0, `paid_with` "PASS" and `pass_valid_to`, no ledger entry, and Transit unchanged;
  - lookup shows `fare` 0 and `pass_valid_to`;
  - a pass ride counts towards the ride cap but not the spend cap;
  - at today + 7 (clock monkeypatch) the normal fare is charged;
  - an unlinked guardian gets 404 on all three routes; no token gives 401;
  - after PUT caps, terminal rides follow them.
- [X] T030 [US4] Implement `transit_overview`, `set_caps` (lock the student, last write wins) and `buy_pass(session, *, student, route_id, key, now)` per research R6 in `backend/app/services/transit.py`:
  - lock the student;
  - check the overlap with `valid_from <= new_to AND valid_to >= new_from`;
  - `post_entry(commit=False)` with key `pass:<key>`, type `PASS_PURCHASE` and description `Weekly pass <code>`;
  - insert the `TransitPass` and commit;
  - catch the IntegrityError race on `journal_entry_id` and return the winner.

  Extend `check_ride_rules` so that a valid pass on this route (`valid_from <= today <= valid_to`) makes the fare 0 and returns the pass. Add `GET /me/students/{id}/transit`, `PUT /me/students/{id}/transit-caps` and `POST /me/students/{id}/passes` to `backend/app/api/guardian.py`, using `linked_student_or_404`.
- [X] T031 [US4] Add a "Transport" section to `frontend/src/app/guardian/students/[id]/student-view.tsx`:
  - the Transit balance;
  - daily ride and spend caps, each with save and clear;
  - active and past passes;
  - a "Buy weekly pass" picker listing `pass_routes` with price, with a confirmation before buying, and the Idempotency-Key created once per confirmation;
  - recent rides (route, stages, fare or "pass", status).

  Add sw/en labels in `frontend/src/lib/i18n.ts`.

**Checkpoint**: US4 tests pass. Quickstart steps 9–11 work.

## Phase 7: User Story 5 - Administrator reviews and voids rides (P3)

**Goal**: Admins list rides and void mistakes through a reversal.
**Independent test**: Charge 300 and void it. Transit is restored, the statement has a REVERSAL, the status is VOIDED, and a second void is refused.

- [X] T032 [P] [US5] Write `backend/tests/test_ride_void.py` (test first). It covers:
  - `GET /admin/rides` filters by operator, date (Dar) and status, newest first, with limit and offset and with `student_name`, `vehicle_plate` and `operator_name`;
  - voiding a paid ride gives 200 VOIDED with `void_entry_id`, `void_reason` and `voided_at`; Transit is restored; the statement shows `REVERSAL` +300; OPERATOR_PAYABLE is back to 0;
  - voiding a pass ride gives 200 VOIDED with `void_entry_id` null and no new journal entry;
  - the same Idempotency-Key returns the same result with one REVERSAL; another key on a voided ride gives 409 `ALREADY_VOIDED`; a key already used by another entry gives 409 `IDEMPOTENCY_CONFLICT`;
  - two concurrent voids with different keys: one succeeds and the other gets `ALREADY_VOIDED`;
  - an unknown ride gives 404; an empty reason gives 422;
  - after a void, the ride no longer counts towards the ride or spend cap;
  - a void racing a new ride for the same student (threads) finishes without deadlock;
  - the trial balance is 0.
- [X] T033 [US5] Implement `list_rides` and `void_ride(session, *, ride_id, reason, key)` in `backend/app/services/transit.py` per research R5:
  1. lock the ride `FOR UPDATE`;
  2. if it is VOIDED, return a replay when `key == ride.void_key`, otherwise raise `ALREADY_VOIDED`;
  3. for a paid ride, call `reverse_entry(key=key, entry_id=ride.journal_entry_id, reason=reason, commit=False)`;
  4. set status, void_key, void_entry_id, void_reason and voided_at, then commit.

  Add `GET /admin/rides` and `POST /admin/rides/{id}/void` to `backend/app/api/transit_admin.py`.
- [X] T034 [US5] Build `frontend/src/app/admin/rides/page.tsx`: filters for operator, date and status; a table (time, student, plate, route, stages, fare or "pass", status); and a void button with an inline reason form, not `window.prompt`. Add a nav link and i18n labels.

**Checkpoint**: All story tests pass.

## Phase 8: Polish & Cross-Cutting

- [X] T035 Run `cd backend; uv run ruff check . ; uv run pytest`. The whole suite is green, including the 227 tests from Phases 1–3.
- [X] T036 Run `cd frontend; npx next typegen; npx tsc --noEmit; npm run lint`. All clean. As in 003, the type check and lint stand in for frontend tests until Playwright arrives; say so in the milestone report.
- [X] T037 Run `git grep --untracked -n -i -E "\bdart\b|\bbrt\b"`. The only matches allowed are the prohibition lines (`.specify/memory/constitution.md`, the spec "MUST NOT" lines and the quoted input in `specs/001-core-ledger/spec.md` and `specs/004-daladala-fares/spec.md`, and earlier task notes). There must be none under `backend/` or `frontend/` (Principle I).
- [X] T038 Run the quickstart desktop demo (steps 1–14 of `specs/004-daladala-fares/quickstart.md`) against the running API (port 8010) and web app (port 3010). Time tap-to-paid (SC-001, < 3 s, from the network timing of `POST /terminal/daladala/rides`) and a full ride from stage pick to the paid screen (SC-002, < 10 s), and record both in a "Measured" note at the end of the quickstart. Run the Android tap if a device is available; otherwise report it as not run. Also check for regressions: a canteen terminal set up before this phase (credentials under the old `kadi.terminal` key) still opens with its device after the key migration, and can make a sale.
- [X] T039 [P] Update `README.md`: mark phase 4 `004-daladala-fares` ✅ with a demo link to `specs/004-daladala-fares/quickstart.md`.
- [X] T040 [P] Update the project memory file `kadi-moja-project.md` with the phase 4 status and prepare the commit message for the owner. **Do not stage, commit or push.**

## Dependencies

- Setup (T001–T003) → Foundational (T004–T012) → every story.
- US1 (T013–T019) is the MVP. US2 (T020–T024) completes `fares.quote` and `check_ride_rules`, so it comes after T015.
- US3 (T025–T028) needs only Foundational for most of its assertions. Its fare-change and route-move assertions need T015/T016.
- US4 (T029–T031) extends `check_ride_rules`, so it comes after T023.
- US5 (T032–T034) needs T015. Its pass-ride void case needs T030.
- Polish comes last.

Within a story, tests come first and must fail, then services, then routes, then UI.

## Parallel examples

- Setup: T002 ∥ T003.
- US1: T013 ∥ T014 (tests), then T017 ∥ T018, and T019 after T017 (frontend) while T015 and T016 are done on the backend.
- US2: T020 ∥ T021 ∥ T022.
- After US2: the US3, US4 and US5 test files (T025, T029, T032) can be written in parallel, and T027 can go alongside T026.

## Implementation strategy

1. **MVP**: Phases 1–3 give a signed conductor terminal that charges Transit with simulate tap. Stop and check against the US1 independent test.
2. Add US2, the exact fare engine and the caps, which completes the P1 milestone: fare engine tests across the stage matrix plus a tap end to end.
3. Add US3, then US4, then US5. Check each at its checkpoint.
4. Polish, then hand the commit message to the owner.
