# Implementation Plan: Offline Terminals and Sync

**Branch**: `005-offline-sync` | **Date**: 2026-12-11 | **Spec**: [spec.md](spec.md)
**Input**: Feature specification from `specs/005-offline-sync/spec.md`

## Summary

The canteen and daladala terminals become offline-first. The work has three parts.

**Snapshot.** Every 5 minutes while online, and after each sync, a terminal downloads a signed offline snapshot of the cards it may serve:
- status;
- first name;
- pocket balance and effective offline limit;
- today's counters, passes and disallowed menu items (never allergens);

plus its menu or route.

**Offline taps.** When the network is down, or a charge gets no answer, the terminal decides the tap from the snapshot plus its own local journal. It applies the same rules as online, plus `balance − Q − amount ≥ −limit`. It stores the tap in IndexedDB with the same client UUID and a per-device sequence number, taken in one transaction. Taps are refused once the snapshot is more than 24 h old.

**Sync.** Queued taps are synced in ordered, signed batches of up to 100. The server posts each tap as of its own time, in its own transaction, through the existing `charge` and `ride` paths in an offline mode:
- references already recorded → `DUPLICATE`;
- taps that cannot be recorded (unknown card, item, route or pass, bad contents, reference conflict) → rejected and stored;
- any other broken rule → posted anyway, with `post_entry(allow_negative=True)`, and flagged in `offline_exceptions`.

Online paths never take a pocket negative. A negative pocket refuses online debits, and top-ups clear it. Administrators manage the default and per-card offline limits. They see per-device sync status (last refresh and sync, reported queue, gaps, rejections), review exceptions and list negative balances.

## Technical Context

**Language/Version**: Python 3.13 (backend), TypeScript / Next.js 16 App Router (frontend), Node 24 (for `node --test`)
**Primary Dependencies**: FastAPI, SQLAlchemy 2.x, Alembic, Pydantic v2, psycopg 3. No new packages. The frontend uses IndexedDB through a small hand-written wrapper, and the existing WebCrypto signing in `lib/terminal.ts`.
**Storage**: PostgreSQL 17.
- New tables: `offline_limit_defaults`, `offline_exceptions` and `sync_rejections`.
- Changed tables: `cards` (offline limit overrides), `devices` (refresh and sync state), and `sales` and `rides` (`offline`, `device_seq`, `synced_at`, `device_tapped_at`).
- Migration `0005`.
- The browser uses IndexedDB `kadi-terminal`, with stores `meta` and `journal`.

**Testing**:
- Backend: pytest against real Postgres (`kadi_test`), reusing the `signed()` factory and the transit and canteen factories.
- Frontend: the pure decision module is tested with `node --test`.

**Target Platform**: Android Chrome terminals (PWA, HTTPS) and desktop browsers for simulate tap.
**Project Type**: Web application (backend API + frontend)
**Performance Goals**:
- An offline tap reaches "paid" in under 2 s (SC-001).
- 500 queued taps sync in under 1 minute on a LAN (SC-004): 5 batches of 100, each tap in its own short transaction.
- A snapshot for a few thousand cards uses a fixed number of grouped queries.

**Constraints**:
- Integer TZS only.
- "Today" is the Dar es Salaam day of the tap time.
- Request timestamps within ±300 s of server time.
- The offline window is 24 h.
- At most 100 taps per batch.

**Scale/Scope**: A pilot of a few schools and a few dozen vehicles, with thousands of cards.

## Constitution Check

| Principle | Status | How |
| --- | --- | --- |
| I. Daladala-only | PASS | Only canteen and daladala terminals take part. FR-028 forbids anything else, and the quickstart runs the grep check. |
| II. Ledger integrity | PASS | Offline taps post balanced entries through `post_entry`, with the same idempotency keys as online, so a tap is charged exactly once across online, offline and repeated syncs. `allow_negative` is used only by offline sync; every online path keeps the non-negative check (FR-022, SC-006). The ledger stays append-only, and voids use the existing reversal. |
| III. Pocket separation | PASS | Offline sales debit only Meals and rides only Transit. The snapshot holds only the relevant pocket. Transfers still need the guardian, and are refused from a negative pocket. |
| IV. Offline-first | PASS (this phase delivers it) | Taps are queued locally with a client UUID and a per-device sequence number, and synced idempotently. Risk is bounded by the server-issued per-card offline limit, the blocklist in the snapshot and the 24 h window. This ends the deviation recorded in 003 and 004. |
| V. Security & privacy | PASS | Snapshot and sync are signed and kind-guarded, and a revoked device's sync is refused. The snapshot holds no allergens, guardians or the other pocket, and a canteen terminal sees only its own school. The remaining risk of a stolen device (names, classes and balances on it) is recorded in the spec assumptions. |
| VI. Test-first | PASS | Tests come before code: backend sync idempotency, exceptions vs rejections, the tap-time day, negative balance rules and the gap computation; frontend offline decision rules with `node --test`. |
| VII. Small phases | PASS | No delta snapshots, background-sync service worker, debt collection or SMS (Phase 6). It uses boring tools: IndexedDB, and the Node test runner already installed. |

Post-design re-check: PASS. There are two small, backward-compatible refactors:
- `check_rules` and `check_ride_rules` gain a "collect" form that returns violation codes; the online path raises the first, as before.
- `post_entry` gains `allow_negative=False`.

## Project Structure

### Documentation (this feature)

```text
specs/005-offline-sync/
├── spec.md  plan.md  research.md  data-model.md  quickstart.md
├── contracts/api.md
└── checklists/requirements.md
```

### Source Code

```text
backend/
├── app/
│   ├── ledger/service.py          # post_entry(allow_negative=False)
│   ├── ledger/errors.py           # + ALREADY_REVIEWED
│   ├── models/offline.py          # OfflineLimitDefault, OfflineException, SyncRejection
│   ├── models/canteen.py          # Device: + last_refresh_at, last_sync_at, reported_queue_length; Sale: + offline cols
│   ├── models/transit.py          # Ride: + offline cols
│   ├── models/card.py             # + offline_limit_meals, offline_limit_transit
│   ├── services/canteen.py        # sale_violations(); charge(..., offline=OfflineTap)
│   ├── services/transit.py        # ride_violations(); ride(..., offline=OfflineTap)
│   ├── services/offline.py        # limits, snapshots, sync loop, exceptions, rejections, device status, negatives
│   ├── schemas/offline.py
│   └── api/
│       ├── terminal_canteen.py    # + GET offline-data, POST sync
│       ├── terminal_daladala.py   # + GET offline-data, POST sync
│       ├── offline_admin.py       # /admin/offline-limits, /admin/cards/{id}/offline-limits, /admin/devices/sync,
│       │                          # /admin/offline/exceptions, /admin/offline/rejections, /admin/students/negative-balances
│       └── (main.py registers offline_admin)
├── migrations/versions/0005_offline_sync.py
└── tests/
    ├── test_offline_limits.py  test_offline_snapshot.py  test_sync_canteen.py  test_sync_daladala.py
    ├── test_sync_idempotency.py  test_offline_exceptions.py  test_negative_balance.py  test_device_sync_status.py

frontend/
├── package.json                   # + "test": "node --test src/**/*.test.ts"
├── tsconfig.json                  # + allowImportingTsExtensions
└── src/
    ├── lib/offline/
    │   ├── types.ts               # snapshot, journal, sync types
    │   ├── decide.ts + decide.test.ts   # pure offline rules (sale, ride, lookup, staleness, Q)
    │   ├── idb.ts                 # IndexedDB wrapper (meta, journal)
    │   ├── store.ts               # snapshot save/load, enqueue (seq + journal in one tx), journal queries
    │   └── sync.ts                # sync-then-refresh cycle, batching, single-flight
    ├── lib/use-offline-terminal.ts  # hook: status, queue count, last refresh/sync, syncNow
    ├── lib/terminal.ts            # + offlineData/sync API calls
    ├── lib/i18n.ts                # + offline labels and reasons
    ├── components/offline-status.tsx # header bar for both terminals
    └── app/
        ├── terminal/canteen/terminal.tsx   # offline lookup + charge fallback
        ├── terminal/daladala/terminal.tsx  # offline lookup + ride fallback
        ├── admin/terminals/page.tsx        # limits, device sync status, exceptions, rejections, negative balances
        ├── admin/layout.tsx                # + nav link
        ├── admin/students/[id]/student-view.tsx  # card offline limit override, "owed"
        ├── admin/sales/page.tsx, admin/rides/page.tsx  # offline badge
        └── guardian/students/[id]/student-view.tsx     # negative shown as owed
```

**Structure Decision**: Extend the existing layout. The offline concerns that span both terminals (limits, snapshot assembly, the sync loop, admin views) live in a new `services/offline.py`. The kind-specific posting stays in `canteen.py` and `transit.py`, so one function per kind owns the rules, online and offline. On the frontend, the offline logic is split into a pure, tested `decide.ts` and thin storage and sync modules.

## Complexity Tracking

No constitution violations. Principle IV, deferred in 003 and 004, is delivered here.
