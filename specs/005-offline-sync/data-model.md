# Data Model: Offline Terminals and Sync

Migration `0005_offline_sync`. All amounts are whole TZS (BIGINT). All times are `timestamptz`.

## New tables

### offline_limit_defaults

| Column | Type | Rules |
| --- | --- | --- |
| pocket | VARCHAR(10) PK | `IN ('MEALS','TRANSIT')` |
| amount | BIGINT NOT NULL | `>= 0` |
| updated_at | timestamptz NOT NULL | default now() |

Seeded by the migration: MEALS 2000, TRANSIT 1000.

### offline_exceptions

A posted offline tap that broke one or more rules at the server (FR-017, FR-027).

| Column | Type | Rules |
| --- | --- | --- |
| id | UUID PK | |
| device_id | UUID FK devices NOT NULL | |
| sale_id | UUID FK sales UNIQUE NULL | |
| ride_id | UUID FK rides UNIQUE NULL | |
| student_id | UUID FK students NOT NULL | for filtering |
| codes | VARCHAR(30)[] NOT NULL | non-empty; values from the exception code list |
| status | VARCHAR(10) NOT NULL | `IN ('OPEN','REVIEWED')`, default OPEN |
| note | VARCHAR(300) NULL | required when REVIEWED |
| reviewed_at | timestamptz NULL | set iff REVIEWED |
| created_at | timestamptz NOT NULL | |

CHECKs:
- `(sale_id IS NULL) <> (ride_id IS NULL)`;
- `cardinality(codes) >= 1`;
- `(status = 'REVIEWED') = (reviewed_at IS NOT NULL AND note IS NOT NULL)`.

Index: (status, created_at).

**State**: OPEN → REVIEWED (final). Reviewing again is refused with `ALREADY_REVIEWED`.

**Exception codes**: `CARD_BLOCKED`, `WRONG_SCHOOL`, `ITEM_NOT_ALLOWED`, `NO_MEAL_SESSION`, `MEAL_ALREADY_TAKEN`, `DAILY_LIMIT_EXCEEDED`, `RECENT_TAP`, `PASS_INVALID`, `OFFLINE_LIMIT_EXCEEDED`, `CLOCK_SUSPICIOUS`.

### sync_rejections

A synced tap that could not be recorded (FR-016).

| Column | Type | Rules |
| --- | --- | --- |
| id | UUID PK | |
| device_id | UUID FK devices NOT NULL | |
| client_id | UUID NOT NULL | UNIQUE with device_id |
| seq | INTEGER NOT NULL | `>= 1` |
| tapped_at | timestamptz NOT NULL | as sent |
| code | VARCHAR(30) NOT NULL | `CARD_UNKNOWN`, `ITEM_UNAVAILABLE`, `STAGE_INVALID`, `PASS_UNKNOWN`, `VALIDATION`, `IDEMPOTENCY_CONFLICT` |
| detail | VARCHAR(300) NOT NULL | |
| payload | JSONB NOT NULL | the tap as received, for the administrator |
| created_at | timestamptz NOT NULL | |

Index: (device_id, seq).

## Changed tables

### cards

- `offline_limit_meals` BIGINT NULL, CHECK `>= 0`. Null means use the default.
- `offline_limit_transit` BIGINT NULL, CHECK `>= 0`.

### devices

- `last_refresh_at` timestamptz NULL: set on each snapshot.
- `last_sync_at` timestamptz NULL: set on each sync.
- `reported_queue_length` INTEGER NOT NULL DEFAULT 0, CHECK `>= 0`.

### sales and rides (same four columns on each)

- `offline` BOOLEAN NOT NULL DEFAULT false.
- `device_seq` INTEGER NULL, CHECK `device_seq >= 1`.
- `synced_at` timestamptz NULL.
- `device_tapped_at` timestamptz NULL: the device's time, kept when it was replaced because of a suspicious clock.
- CHECK `offline = (device_seq IS NOT NULL) AND offline = (synced_at IS NOT NULL)`.
- Index: (device_id, device_seq) WHERE device_seq IS NOT NULL.
- `created_at` keeps its meaning, "when the tap happened". For an offline tap it is the tap time, or the sync time when the clock was suspicious.

### journal_entries

No schema change. `post_entry(..., allow_negative=False)` gains the flag (research R3).

## Derived values

- **Effective offline limit** (card, pocket) = the card override, else the default for that pocket.
- **Device max seq** = max of `device_seq` over the device's sales and rides, and of `seq` over its rejections.
- **Gaps** = `generate_series(1, max seq)` minus the received seqs.
- **Lagging** = `reported_queue_length > 0` AND (`last_sync_at` IS NULL OR older than 24 h).
- **Negative balance students** = students with a STUDENT_MEALS or STUDENT_TRANSIT balance below 0.

## Snapshot records (not stored on the server)

**Canteen card**:
```text
{ uid, status: "ACTIVE"|"BLOCKED",
  // only when ACTIVE:
  first_name, class_name, balance, offline_limit,
  daily_limit | null, spent_today, sessions_used: [code], disallowed_item_ids: [uuid] }
```
Only cards of students of the canteen's school are included. Cards with any status are listed, so blocked ones are refused offline.

**Daladala card**:
```text
{ uid, status: "ACTIVE"|"BLOCKED",
  // only when ACTIVE:
  first_name, balance, offline_limit, ride_cap | null, spend_cap | null,
  rides_today, spent_today, last_ride_at | null (on this vehicle, today),
  pass: { id, valid_from, valid_to } | null  (on the vehicle's current route, valid today or later) }
```

## Terminal-side records (IndexedDB, research R7)

- `meta["seq:<kind>"]`: integer, the last sequence number used.
- `meta["snapshot:<kind>"]`: `{ data: Snapshot, fetched_at_local }`.
- `journal[client_id]`:
  ```text
  { client_id, kind, seq | null (null = taken online), state: QUEUED|DONE|REJECTED,
    tapped_at, snapshot_issued_at | null, card_uid, pocket_amount,
    meal_qty, session_code, route_id, payload (the body to sync),
    result | null, done_at_local | null }
  ```
