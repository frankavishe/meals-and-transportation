# Implementation Plan: Canteen Point of Sale

**Branch**: `003-canteen-pos` | **Date**: 2026-12-10 | **Spec**: [spec.md](spec.md)
**Input**: Feature specification from `specs/003-canteen-pos/spec.md`

## Summary

A school gets a canteen with meal sessions and a menu. Administrators register canteen terminals, which sign every request with a per-device secret derived from a server master key. The terminal is an installable Next.js PWA at `/terminal/canteen`. It reads the card UID with Web NFC (or a simulate-tap field), shows a privacy-minimal preview, and charges the student's MEALS pocket.

A sale is checked under a row lock on the student:
- the card is active and from the canteen's school;
- no item carries an allergen the guardian marked;
- one meal per session per day;
- the daily limit is the lower of the school default and the guardian limit;
- the pocket does not go below zero.

The sale is then posted as one `MEAL_PURCHASE` entry (STUDENT_MEALS → MERCHANT_PAYABLE), in the same transaction as the sale row. It is idempotent by the terminal's `client_sale_id`. Administrators list sales and void them with the existing reversal. Guardians set allergens and a daily limit in the portal.

## Technical Context

**Language/Version**: Python 3.13 (backend), TypeScript / Next.js 16 App Router (frontend)
**Primary Dependencies**: FastAPI, SQLAlchemy 2.x, Alembic, Pydantic v2, psycopg 3. No new packages. HMAC uses the Python stdlib `hmac`. The browser uses WebCrypto and Web NFC (`NDEFReader`).
**Storage**: PostgreSQL 17, with new tables `canteens`, `meal_sessions`, `menu_items`, `student_allergens`, `devices`, `device_nonces`, `sales` and `sale_items`. New columns: `schools.daily_meal_limit` and `students.guardian_daily_meal_limit`. New entry type `MEAL_PURCHASE`.
**Testing**: pytest against real Postgres (`kadi_test`). Device signing is exercised through a test helper that signs like the terminal does.
**Target Platform**: Local development on Windows. The terminal runs on Android Chrome over HTTPS (Web NFC requirement), and desktops use the simulate-tap field.
**Project Type**: Web application (backend API + frontend)
**Performance Goals**: The time from tap to "paid" is under 3 s on a LAN (SC-001).
**Constraints**:
- Integer TZS only.
- Request timestamps within ±300 s of server time.
- "Today" is the calendar day in Africa/Dar_es_Salaam.
- Online only: no offline queue until 005.
**Scale/Scope**: Pilot schools, one canteen each, a few terminals per canteen, a few hundred sales per lunch session.

## Constitution Check

| Principle | Status | How |
| --- | --- | --- |
| I. Daladala-only | PASS | No transit changes. The device `kind` column allows only `CANTEEN` now; daladala conductor devices come in 004. The grep check stays in the quickstart. |
| II. Ledger integrity | PASS | `MEAL_PURCHASE` is a normal balanced entry through `post_entry(commit=False)`, committed together with the sale row. Ledger key `meal:<device_id>:<client_sale_id>`, a unique (device_id, client_sale_id) and a unique `sales.journal_entry_id` give exactly one charge. `post_entry` still refuses a negative pocket. A void uses `reverse_entry`, so nothing is updated or deleted in the ledger. Amounts are BIGINT. |
| III. Pocket separation | PASS | A sale debits only `STUDENT_MEALS`. Transit is never touched. |
| IV. Offline-first | DEFERRED (justified, see Complexity Tracking) | The terminal is online only in this phase, which deviates from a MUST. It tells the cashier when it is offline instead of appearing to charge. The device id, `client_sale_id` and per-request nonce are the groundwork for the 005 sync. **The canteen terminal must not be used in real service until 005 ships.** |
| V. Security & privacy | PASS | Every terminal request is HMAC-signed with a per-device secret, and timestamp and nonce stop replays. Revoked devices are refused. The master key lives in `.env`, and the app refuses to start outside dev with the placeholder. The secret is shown once and never stored. The lookup returns only first name, class, balance and allowance. Allergens come from a fixed list, are never shown at the terminal, and are editable only by linked guardians (404 otherwise). |
| VI. Test-first | PASS | Tests for device auth, each sale rule, idempotent replay, concurrency, void and guardian scoping are written before the code |
| VII. Small phases | PASS | One canteen per school, online only, no cashier login, a single merchant payable account. Settlement and roles wait for Phase 7. |

Post-design re-check: PASS, with Principle IV deferred as recorded below. There is one small, backward-compatible change to the ledger API: `reverse_entry` gets a `commit: bool = True` keyword, passed through to `post_entry`, so a void can mark its sale in the same transaction. Existing callers are unchanged.

## Project Structure

### Documentation (this feature)

```text
specs/003-canteen-pos/
├── spec.md  plan.md  research.md  data-model.md  quickstart.md
├── contracts/api.md
└── checklists/requirements.md
```

### Source Code

```text
backend/
├── app/
│   ├── config.py                  # + device_secret_master, device_clock_skew_s
│   ├── ledger/errors.py           # + canteen and device error codes
│   ├── models/ledger.py           # + MEAL_PURCHASE
│   ├── models/school.py, people.py  # + daily_meal_limit, guardian_daily_meal_limit
│   ├── models/canteen.py          # Canteen, MealSession, MenuItem, StudentAllergen, Device, DeviceNonce, Sale, SaleItem
│   ├── services/device_auth.py    # derive_secret, string_to_sign, verify_request
│   ├── services/canteen.py        # menu/session/device admin, lookup, charge, void, effective_limit
│   ├── schemas/canteen.py
│   └── api/
│       ├── deps.py                # + CurrentDevice
│       ├── terminal_canteen.py    # /terminal/canteen/...
│       ├── canteens_admin.py      # /admin/canteens, /admin/devices, /admin/sales, school limit
│       ├── guardian.py            # + allergens, meal-limit
│       └── dev.py                 # + /dev/canteen/seed
├── migrations/versions/0003_canteen.py
└── tests/
    ├── factories.py (+ canteen helpers, signed requests)
    ├── test_device_auth.py  test_canteen_admin.py  test_canteen_sales.py
    ├── test_canteen_concurrency.py  test_canteen_void.py
    └── test_guardian_canteen.py

frontend/src/
├── lib/terminal.ts  lib/i18n.ts (+labels)
└── app/
    ├── manifest.ts
    ├── terminal/canteen/page.tsx + terminal.tsx   # setup, menu, cart, tap, result
    ├── admin/canteens/page.tsx + [id]/page.tsx    # canteen, sessions, items, devices
    ├── admin/sales/page.tsx
    └── guardian/students/[id]/student-view.tsx    # + allergens, daily limit
```

**Structure Decision**: Extend the existing `backend/` + `frontend/` layout. Device auth gets its own service module, because the daladala conductor terminal in 004 reuses it.

## Complexity Tracking

| Violation | Why needed | Simpler alternative rejected because |
| --- | --- | --- |
| Principle IV (offline-first terminals) is not met in this phase: the canteen terminal works online only. | Principle VII asks for small, demonstrable phases. The approved master plan puts the offline queue, idempotent sync, per-card offline limits and blocklist in 005, which builds on this phase's device auth and `client_sale_id`. Bounded by: the terminal refuses to charge when offline and says so, and it **must not be used in real service until 005**. This is recorded as a spec assumption. | Building offline sales now would put offline risk limits, blocklists and sync conflict handling into this phase, about doubling its size before the basic sale path is proven. |
