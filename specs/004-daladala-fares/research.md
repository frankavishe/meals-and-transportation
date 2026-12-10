# Research: Daladala Fares

## R1. Fare engine

- **Decision**: A pure module, `app/services/fares.py`, with:
  ```text
  quote(fare_kind, bands, stage_count, boarding_seq, alighting_seq | None) -> Quote(stages, student_fare, adult_fare)
  ```
  - `bands` is a list of `(stages, adult_fare, student_fare)`, and `stage_count` is the number of stages on the route.
  - Both seqs must be in `1..stage_count`, otherwise `STAGE_INVALID`.
  - **STAGE**: the alighting stage is required and must differ from the boarding stage. stages = |boarding − alighting|, and the band is the one for `min(stages, max band)`.
  - **FLAT**: there is exactly one band (stages = 1). The alighting stage is optional; when given, it must be valid and different. The fare is the band's.
- **Rationale**: The fare decides who loses money, so it must be verifiable without a database. A pure function lets `test_fare_engine.py` walk every ordered pair of stages on several routes (the milestone, SC-003). Direction does not matter because daladala fares are symmetric along a route.
- **Alternatives**:
  - Fares per stage pair (an N×N matrix): exact, but heavy to enter and maintain. Bands match how LATRA publishes fares by distance.
  - Per-kilometre pricing: there is no distance data, and it is not how conductors charge.

## R2. Fare storage and change

- **Decision**: `routes.fare_kind` is `FLAT` or `STAGE`, and `fare_bands(route_id, stages, adult_fare, student_fare)` has PK (route_id, stages). `PUT /admin/routes/{id}/fare` replaces kind and bands in one transaction. Validation:
  - bands run 1..N with no gaps;
  - FLAT has exactly one band;
  - every fare is above 0;
  - each student fare is at most its adult fare.

  A route without bands has no fare, and rides on it are refused with `NO_ROUTE`, because the route is not ready.
- **History**: There is no fare version table. Each ride snapshots `boarding_stage`, `alighting_stage` (names), `stages` and `fare`, which is all that later reading needs (spec US3 scenario 4).
- **Peak/off-peak**: Out of scope (spec assumption). A later `fare_bands.period` column could add it without changing rides.

## R3. Device kind and route guarding

- **Decision**: Extend `ck_devices_kind` to `kind IN ('CANTEEN','DALADALA')` and add `devices.vehicle_id` (FK vehicles, nullable), with `ck_devices_vehicle`: `kind <> 'DALADALA' OR vehicle_id IS NOT NULL`. `verify_request` in `app/services/device_auth.py` is used as it is, because the signature, nonce and skew rules do not depend on the kind.
- **Guarding**: `app/api/deps.py` gets a factory `device_of_kind(kind)` and the aliases `CanteenDevice` and `DaladalaDevice`. After verification, a wrong kind raises 401 `DEVICE_UNAUTHORISED`. `terminal_canteen.py` switches to `CanteenDevice`. Without this, a daladala device would reach canteen code with `canteen_id = None`.
- **Registration**: `POST /admin/vehicles/{id}/devices` returns `(device, derive_secret(id))` once, as in 003. The existing `GET /admin/devices` (with a new optional `kind` filter) and `POST /admin/devices/{id}/revoke` serve both kinds.
- **Binding**: The terminal follows its vehicle. Moving the vehicle to another route changes what the terminal sees on its next `GET /terminal/daladala/route` (spec US3 scenario 5).

## R4. Ride charge flow

`ride(session, *, device, card_uid, boarding_seq, alighting_seq, client_ride_id, now)` mirrors `charge()` in `app/services/canteen.py`:

1. `request_hash` = sha256 of canonical JSON `{card_uid (normalised), boarding_seq, alighting_seq}`.
2. Replay by (device_id, client_ride_id): the same hash returns `(ride, True)`, and a different hash raises `IDEMPOTENCY_CONFLICT`.
3. Load the vehicle, its route, stages and bands. A missing route, an inactive vehicle or route, or no bands gives `NO_ROUTE`. Then call `fares.quote(...)`.
4. `resolve_active_card(session, uid)` raises `CARD_UNKNOWN` or `CARD_BLOCKED`. It has no school check, because fares are not tied to a school.
5. Lock the student `FOR UPDATE` and re-check the replay under the lock.
6. **Recent tap**: if the same card has a POSTED ride on the same vehicle created in the last 120 s, refuse with 409 `RECENT_TAP`, carrying `ride_id`.
7. **Pass**: a pass for this student and route with `valid_from <= today <= valid_to` makes the fare 0 and sets `pass_id`.
8. **Ride cap**: if `transit_daily_ride_cap` is set and today's POSTED rides plus 1 exceed it, refuse with `DAILY_LIMIT_EXCEEDED` and `{cap: "RIDES", remaining_today: 0}`.
9. **Spend cap** (paid rides only): if `transit_daily_spend_cap` is set and the sum of today's POSTED ride fares plus this fare exceeds it, refuse with `DAILY_LIMIT_EXCEEDED` and `{cap: "SPEND", remaining_today}`.
10. If the fare is above 0, call `post_entry(commit=False)` with key `fare:<device_id>:<client_ride_id>` (78 characters), type `FARE_PAYMENT`, description `Daladala <code>: <boarding> → <alighting>` and postings `[(transit, -fare), (operator_payable, +fare)]`. `INSUFFICIENT_FUNDS` comes from the ledger.
11. Insert the `Ride` with its snapshots, operator, vehicle, conductor (the vehicle's current one, if any), card and device, then commit.
12. On an IntegrityError against `uq_rides_device_client` or `rides.journal_entry_id`, roll back and return the winner as a replay.

- **Rule order rationale**: Rule errors (stage, route) come before card checks, because they are the conductor's to fix. They also come before the lock, so bad input never waits on a lock. The recent-tap check comes before the caps so a nervous double tap is reported as "already paid", not as "limit reached".

## R5. Pass rides and voids

- **Decision**: A pass ride has `fare = 0`, `pass_id` set and `journal_entry_id` null. The CHECKs `(fare > 0) = (journal_entry_id IS NOT NULL)` and `(pass_id IS NOT NULL) = (fare = 0)` hold this. Pass rides count towards the ride cap and not towards the spend cap.
- **Void**: `void_ride(session, *, ride_id, reason, key)` works like this:
  1. Lock the ride `FOR UPDATE`.
  2. If it is VOIDED, return it as a replay when `key == ride.void_key`, otherwise raise `ALREADY_VOIDED`.
  3. For a paid ride, call `reverse_entry(key=key, entry_id=ride.journal_entry_id, reason=reason, commit=False)`.
  4. Set status, `void_key`, `void_entry_id` (null for a pass ride), `void_reason` and `voided_at`, then commit.

  `void_key` is stored on the row because a pass ride has no reversal entry that could carry the key. CHECK: `(status = 'VOIDED') = (void_key IS NOT NULL)`, plus `void_entry_id IS NULL OR status = 'VOIDED'`.
- **Alternatives**: Posting a zero-amount entry for a pass ride was rejected. The ledger refuses zero postings, and a ride that moves no money should not appear on the statement.

## R6. Weekly pass purchase

- **Decision**: `buy_pass(session, *, student, route_id, key, now)` does the following:
  - The route must be active and have `pass_price`, otherwise `NO_PASS_PRICE`.
  - It locks the student.
  - A pass for the same student and route whose validity overlaps `[today, today + 6]` raises `PASS_ACTIVE`.
  - It posts a `PASS_PURCHASE` entry with key `pass:<Idempotency-Key>`, postings Transit −price and OPERATOR_PAYABLE +price, and description `Weekly pass <code>`. Then it inserts the `TransitPass` (price snapshot, operator, journal_entry_id unique) and commits.
  - A replay of the same key and body returns the same pass (200). The same key with another body raises `IDEMPOTENCY_CONFLICT` from the ledger.
- **Validity**: `valid_from` = today (Dar) and `valid_to` = valid_from + 6 days, both inclusive (7 calendar days).
- **Not in this phase**: refunds, cancellations, and starting a pass on a future date.

## R7. Daily caps

- **Decision**: `students.transit_daily_ride_cap` (INTEGER, CHECK > 0 when set) and `students.transit_daily_spend_cap` (BIGINT, CHECK > 0 when set). Any linked guardian sets them through `PUT /me/students/{id}/transit-caps`, and the last save wins, as with the meal limit. "Today" uses `today_bounds()` from `app/services/canteen.py`, which moves to a shared helper in `app/services/clock.py` (alongside `clock()`) so both services use the same day.
- **Pass purchases** do not count towards the spend cap. The guardian made that payment on purpose, and the cap guards against tap spending.

## R8. Concurrency and lock order

- **Decision**: A ride and a pass purchase lock the student row first, then the accounts inside `post_entry` (in id order). A void locks the ride, then the accounts. This is the same as 003 R1, so no path takes the student lock after an account lock.
- **Known limit**: Every paid ride locks the single OPERATOR_PAYABLE row, just as canteen sales lock MERCHANT_PAYABLE. That is fine at pilot scale; per-operator accounts come with Phase 7.

## R9. Privacy of the lookup

- **Decision**: `POST /terminal/daladala/lookup` returns:
  - `first_name`;
  - `transit_balance`;
  - `fare` (0 when a pass applies) and `stages`;
  - `pass_valid_to` (or null);
  - `rides_today`, `rides_remaining_today` and `spend_remaining_today` (each null when no cap is set);
  - `recent_tap` (bool).

  It returns no school, class, guardian, Meals balance or ride history. Unknown and blocked cards get the same codes as a ride.
- **Rationale**: The conductor needs to know the student can pay and how much, and nothing else (Principle V, PDPA 2022).

## R10. Plate and phone normalisation

- **Decision**: Plates are stored upper-case with internal spaces removed (`t 123 abc` → `T123ABC`), are unique, and match `^[A-Z0-9]{4,10}$`. Conductor phones reuse `PhoneNumber` from `app/schemas/common.py`.
