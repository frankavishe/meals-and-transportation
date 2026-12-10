# Implementation Plan: Daladala Fares

**Branch**: `004-daladala-fares` | **Date**: 2026-12-10 | **Spec**: [spec.md](spec.md)
**Input**: Feature specification from `specs/004-daladala-fares/spec.md`

## Summary

Administrators register daladala operators (a SACCO or an owner), their vehicles, conductors and routes. A route has a LATRA code, ordered stages and one fare rule: flat, or bands by the number of stages travelled, each band with an adult and a student fare. A conductor terminal is bound to a vehicle and reuses the signed-device protection from 003. It runs as an installable PWA at `/terminal/daladala`. The conductor picks the boarding and destination stages, the server quotes the student fare, and the student taps.

A ride is checked under a row lock on the student:
- the card is active;
- the stages are on the vehicle's route;
- the same card did not pay on this vehicle in the last 2 minutes;
- a valid weekly pass on this route makes the ride free;
- the guardian's daily ride and spend caps hold;
- the Transit pocket does not go below zero.

A paid ride posts one `FARE_PAYMENT` entry (STUDENT_TRANSIT → OPERATOR_PAYABLE), in the same transaction as the ride row. It is idempotent by the terminal's `client_ride_id`. Guardians set the caps and buy weekly passes per route (`PASS_PURCHASE`, the same accounts). Administrators list rides and void them with the existing reversal.

The fare engine is a pure function, unit-tested across every stage pair (the milestone).

## Technical Context

**Language/Version**: Python 3.13 (backend), TypeScript / Next.js 16 App Router (frontend)
**Primary Dependencies**: FastAPI, SQLAlchemy 2.x, Alembic, Pydantic v2, psycopg 3. No new packages. The terminal reuses `frontend/src/lib/terminal.ts` (WebCrypto HMAC, Web NFC).
**Storage**: PostgreSQL 17.
- New tables: `operators`, `conductors`, `routes`, `route_stages`, `fare_bands`, `vehicles`, `transit_passes` and `rides`.
- Changed tables: `devices` gains `vehicle_id` and kind `DALADALA`; `students` gains `transit_daily_ride_cap` and `transit_daily_spend_cap`.
- New entry types `FARE_PAYMENT` and `PASS_PURCHASE`. Migration `0004`.

**Testing**: pytest against real Postgres (`kadi_test`). The fare engine has pure unit tests with no database. Signed terminal calls reuse the `signed()` factory from 003.
**Target Platform**: Local development on Windows. The terminal runs on Android Chrome over HTTPS, and desktops use simulate tap.
**Project Type**: Web application (backend API + frontend)
**Performance Goals**: The time from tap to "paid" is under 3 s on a LAN (SC-001). A full ride takes under 10 s (SC-002).
**Constraints**:
- Integer TZS only.
- "Today" is the calendar day in Africa/Dar_es_Salaam.
- Request timestamps within ±300 s of server time.
- Online only until 005.

**Scale/Scope**: A pilot of a few operators and a few dozen vehicles, with peaks of a few hundred taps per hour.

## Constitution Check

| Principle | Status | How |
| --- | --- | --- |
| I. Daladala-only | PASS | The entities are daladala operators, vehicles, conductors and routes only. Fares are LATRA-style, with a stored student concession. FR-005 forbids anything else. The quickstart runs the grep check; the only matches allowed are the prohibition lines. |
| II. Ledger integrity | PASS | Paid rides and passes are balanced entries through `post_entry(commit=False)`, committed with their row. The ledger keys `fare:<device>:<client_ride_id>` and `pass:<Idempotency-Key>`, together with unique constraints on the rows, give exactly one charge. `post_entry` still refuses a negative pocket. A void uses `reverse_entry`. A pass ride moves no money and has no entry, which a CHECK enforces. |
| III. Pocket separation | PASS | Fares and passes debit only `STUDENT_TRANSIT`. The Meals pocket is never read for payment, and a test asserts it is unchanged. |
| IV. Offline-first | DEFERRED (justified, see Complexity Tracking) | The terminal is online only, as in 003. It refuses to charge offline and says so. `client_ride_id` and the device nonce prepare for the 005 sync. **The daladala terminal must not be used in real service until 005 ships.** |
| V. Security & privacy | PASS | Requests are HMAC-signed per device and replay-protected (003 `device_auth`). A device may call only the routes of its own kind. The lookup returns only first name, Transit balance, fare, pass status and rides left today: no school, class, guardians or Meals. Caps and passes are editable only by linked guardians (404 otherwise). |
| VI. Test-first | PASS | The fare engine matrix, ride rules, idempotent replay, concurrency, passes, caps, void and guardian scoping are all tested before the code. |
| VII. Small phases | PASS | There are no peak fares, conductor login, pass refunds or per-operator settlement. There is one OPERATOR_PAYABLE account, and each row records its operator for Phase 7. |

Post-design re-check: PASS, with Principle IV deferred as recorded below. There is one small, backward-compatible refactor: `resolve_card` in `app/services/canteen.py` is split into a generic `resolve_active_card` (in `app/services/cards.py`) plus the canteen's school check. The canteen terminal routes switch to a kind-checked `CanteenDevice` dependency.

## Project Structure

### Documentation (this feature)

```text
specs/004-daladala-fares/
├── spec.md  plan.md  research.md  data-model.md  quickstart.md
├── contracts/api.md
└── checklists/requirements.md
```

### Source Code

```text
backend/
├── app/
│   ├── ledger/errors.py           # + STAGE_INVALID, NO_ROUTE, RECENT_TAP, PASS_ACTIVE, NO_PASS_PRICE
│   ├── models/ledger.py           # + FARE_PAYMENT, PASS_PURCHASE
│   ├── models/canteen.py          # Device: + kind DALADALA, vehicle_id
│   ├── models/people.py           # Student: + transit_daily_ride_cap, transit_daily_spend_cap
│   ├── models/transit.py          # Operator, Conductor, Route, RouteStage, FareBand, Vehicle, TransitPass, Ride
│   ├── services/fares.py          # pure fare engine: quote()
│   ├── services/clock.py          # clock(), today_bounds(), shared by canteen and transit
│   ├── services/cards.py          # + resolve_active_card
│   ├── services/transit.py        # admin set-up, route view, lookup, ride, passes, caps, list and void
│   ├── schemas/transit.py
│   └── api/
│       ├── deps.py                # + CanteenDevice, DaladalaDevice
│       ├── terminal_canteen.py    # uses CanteenDevice
│       ├── terminal_daladala.py   # /terminal/daladala/...
│       ├── transit_admin.py       # /admin/operators, /admin/routes, /admin/vehicles, /admin/rides
│       ├── guardian.py            # + transit, transit-caps, passes
│       └── dev.py                 # + /dev/daladala/seed
├── migrations/versions/0004_daladala.py
└── tests/
    ├── factories.py (+ transit helpers)
    ├── test_fare_engine.py  test_transit_admin.py  test_daladala_rides.py
    ├── test_daladala_rules.py  test_daladala_concurrency.py  test_ride_void.py
    └── test_guardian_transit.py

frontend/src/
├── lib/i18n.ts (+labels)
└── app/
    ├── manifest.ts                                 # start_url /terminal
    ├── terminal/page.tsx                           # launcher: canteen or daladala
    ├── terminal/daladala/page.tsx + terminal.tsx   # setup, route, stages, fare, tap, result
    ├── admin/daladala/page.tsx + [id]/page.tsx     # operators, vehicles, conductors, devices
    ├── admin/routes/[id]/page.tsx                  # stages, fare bands, pass price
    ├── admin/rides/page.tsx
    └── guardian/students/[id]/student-view.tsx     # + Transport: caps, passes, recent rides
```

**Structure Decision**: Extend the existing layout. Transit gets its own model, service, schema and API modules. The fare engine is a separate pure module, so its tests need no database. `Device` stays in `models/canteen.py` to avoid churn. Moving it to its own module is left for a later refactor.

## Complexity Tracking

| Violation | Why needed | Simpler alternative rejected because |
| --- | --- | --- |
| Principle IV (offline-first terminals) is not met in this phase: the daladala terminal works online only. | The approved master plan puts the offline queue, idempotent sync, per-card offline limits and blocklist in 005 for both terminal kinds. Bounded by: the terminal refuses to charge when offline and says so, and it **must not be used in real service until 005**, as recorded in the spec assumptions. | Building offline rides now would bring offline risk limits and sync conflict handling into this phase before the online fare path is proven, and would duplicate work that 005 does for both terminals. |
