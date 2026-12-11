# Research: Offline Terminals and Sync

## R1. Offline data snapshot

- **Decision**: Each terminal kind gets a signed `GET /terminal/{canteen|daladala}/offline-data`. The answer is one JSON document:
  - `issued_at` (server time) and `day` (the Dar es Salaam date of `issued_at`);
  - `last_seq`: the highest sequence number the server has received from this device;
  - what the terminal needs to price a tap: the canteen's active menu and sessions, or the vehicle's route, stages and bands (the same shapes as `/menu` and `/route`);
  - `cards`: one record per card the terminal may see (see data-model.md). A blocked or replaced card is listed with `status: "BLOCKED"` and its UID only, with no name or balance.
- **Scope**: A canteen terminal gets the cards of its school's students. A daladala terminal gets every issued card. Balances are read with one grouped query (`ledger.balances_for`), and today's counters with one grouped query each, so the snapshot costs a fixed number of queries.
- **Privacy (FR-002)**: Allergens are never sent. For each card, the server computes `disallowed_item_ids`: the active menu items that carry any of the student's allergens. The terminal learns which items to refuse, not why. Guardian data and the other pocket are not sent.
- **Freshness**: The server records `devices.last_refresh_at` on each snapshot. The terminal stores the snapshot with the local time it was fetched. It refuses all taps when that is more than 24 h old (FR-005).
- **Day roll-over**: "Today" counters (spent, rides, sessions used, last ride) are valid only on `day`. If the terminal's Dar es Salaam date differs, it treats them as 0. Passes carry their own dates.
- **Alternatives**: Delta snapshots (changes since version N) would be smaller, but add a change log to every table. At pilot scale (thousands of cards, about 200 bytes each) a full snapshot every 5 minutes is acceptable. A blocklist-only snapshot cannot check limits offline.

## R2. Offline limit

- **Decision**: A table `offline_limit_defaults(pocket PK, amount)` holds the system defaults, seeded with MEALS 2,000 and TRANSIT 1,000. `cards` gains `offline_limit_meals` and `offline_limit_transit`, both nullable (null means use the default). The effective limit is sent per card in the snapshot.
- **Terminal rule (FR-007)**: accept if `balance − Q − amount ≥ −limit`, where Q is this terminal's own spending from that pocket that the snapshot cannot include (R5).
- **Server rule**: the tap is always posted (clarification). If the pocket balance after posting is below `−limit` (the effective limit at sync time), the tap gets the exception `OFFLINE_LIMIT_EXCEEDED`.
- **Alternatives**: A per-school default was rejected by the owner. A per-student override would survive card replacement, but the spec ties the override to the card, which is what the terminal identifies.

## R3. Ledger: allowing a negative pocket for offline taps only

- **Decision**: `post_entry` gains a keyword `allow_negative: bool = False`. Only the offline sale and ride paths pass `True`. Every online path (sales, rides, passes, transfers) keeps the existing check, which already refuses any debit that would leave a student pocket below zero. So a pocket that is already negative refuses all online debits (FR-022) with no new code. Credits (top-ups, reversals) simply add, so they clear a debt first (FR-023).
- **Rationale**: This is the smallest change that keeps the "never negative online" guarantee in one place. No database trigger checks the sign today, so none needs changing.
- **Alternatives**: A separate "debt" account per student was rejected. It would need a new posting pattern on every top-up, and the balance shown to guardians would no longer be one number.

## R4. Sync protocol

- **Decision**: `POST /terminal/{kind}/sync`, signed like every terminal call. Body: `{queue_length, taps: [...]}` with at most 100 taps in ascending `seq`. Each tap carries:
  - `client_id`: the sale or ride UUID, the same idempotency reference used online;
  - `seq`;
  - `tapped_at`: device time;
  - `snapshot_issued_at`;
  - the contents: `card_uid` and `items` with `unit_price` for a sale; `route_id`, `boarding_seq`, `alighting_seq`, `fare` and `pass_id` for a ride.
- The server handles taps one by one, in order, each in its own transaction, so one bad tap never undoes the others. It answers `results[]` in the same order, each with `client_id`, `seq`, and `outcome` ∈ `POSTED | POSTED_WITH_EXCEPTION | DUPLICATE | REJECTED`. A result also carries `exceptions` (codes), or `code`/`detail` for a rejection, plus the sale or ride id when there is one.
- **Idempotency (FR-013)**: The request hash is the same one the online path uses (sale: card and items with quantities; ride: card and stages). So a tap first sent online with an unknown outcome, then queued with the same UUID, is answered `DUPLICATE`. A rejected tap that is sent again is answered `REJECTED` again: `sync_rejections` is unique on (device_id, client_id), and the stored row is returned.
- **Empty sync**: A sync with no taps is allowed. It records `queue_length` and `last_sync_at`, and works as the terminal's heartbeat.
- **Device state (FR-020)**: The sync updates `devices.last_sync_at` and `devices.reported_queue_length`. The highest sequence number and the gaps are computed from `sales.device_seq`, `rides.device_seq` and `sync_rejections.seq` for the device.
- **Alternatives**: One generic `/terminal/sync` endpoint for both kinds would need a discriminated body. Two endpoints reuse `CanteenDevice` and `DaladalaDevice` and the per-kind schemas.

## R5. What the terminal counts itself (Q and today's activity)

- **Decision**: The terminal keeps a local **journal** of every tap it completed, online or offline:
  - `client_id`, `kind`, `card_uid`, `amount`, `meal_qty` and `session_code` (canteen), `route_id` (daladala), `tapped_at`;
  - `state` ∈ `QUEUED | DONE | REJECTED`;
  - `done_at_local`: the local time the server confirmed it.

  The snapshot is stored with `fetched_at_local`. A journal tap is *not reflected* in the snapshot when it is QUEUED, or when it was confirmed after the snapshot was fetched (`done_at_local > fetched_at_local`). Unreflected taps for a card are added to the snapshot's balance use, spent today, rides today, sessions used and last ride.
- **Rationale**: Comparing two local times avoids clock skew between device and server. A tap that was posted but whose answer was lost is counted twice, which is the safe direction (more refusals, never more spending). REJECTED taps were not charged and are not counted.
- **Pruning**: DONE and REJECTED journal rows older than 2 days are deleted at start-up.

## R6. Server posting of an offline tap

- **Decision**: `canteen.charge` and `transit.ride` take an optional `offline: OfflineTap` (seq, tapped_at, snapshot_issued_at, synced_at, plus prices or fare and pass). With it:
  1. **Time**: `created_at` is `tapped_at`, unless it is more than 5 minutes after the sync time, more than 5 minutes before `snapshot_issued_at`, or more than 24 h after it. In those cases it is the sync time and the tap gets `CLOCK_SUSPICIOUS` (FR-018). The original is kept in `device_tapped_at`.
  2. **Reject** (nothing posted, row in `sync_rejections`): `CARD_UNKNOWN`; a sale item that does not exist or belongs to another canteen (`ITEM_UNAVAILABLE`); a route that does not exist or a stage not on it (`STAGE_INVALID`); a pass id that is not this student's pass on this route (`PASS_UNKNOWN`); invalid amounts (`VALIDATION`); a reference conflict (`IDEMPOTENCY_CONFLICT`).
  3. **Rules collect instead of raise**: `check_rules` and `check_ride_rules` (and the card, school and recent-tap checks) are refactored into functions that return a list of violated codes. The online path raises the first, so online behaviour does not change. The offline path records them all: `CARD_BLOCKED`, `WRONG_SCHOOL`, `ITEM_NOT_ALLOWED`, `NO_MEAL_SESSION`, `MEAL_ALREADY_TAKEN`, `DAILY_LIMIT_EXCEEDED`, `RECENT_TAP`, `PASS_INVALID`. They are evaluated at the tap's time, using its day and session (FR-015).
  4. **Price**: The sale uses the terminal's `unit_price` per item, and the ride uses the terminal's `fare`. Either may differ from the current price, because the student was shown it (spec edge case). A ride with `fare = 0` must name `pass_id`, which keeps the `ck_rides_pass` CHECK. If that pass does not cover the tap day, the tap gets `PASS_INVALID`.
  5. **Post**: `post_entry(allow_negative=True)` with the same ledger keys as online (`meal:<device>:<client>` / `fare:<device>:<client>`). Then check the balance after posting against `−limit` (`OFFLINE_LIMIT_EXCEEDED`).
  6. **Record**: The sale or ride is marked `offline = true`, with `device_seq`, `synced_at` and `device_tapped_at`. If there are any codes, one `offline_exceptions` row is written in the same transaction.
- **Concurrency**: The student row lock is taken as online, so concurrent online and offline taps for one student serialise. Two syncs of the same batch race on the existing unique constraints and resolve to `DUPLICATE`.

## R7. Terminal storage

- **Decision**: IndexedDB through a small hand-written promise wrapper (`lib/offline/idb.ts`), with no new package. Database `kadi-terminal` has these stores:
  - `meta`: key–value, holding `seq:<kind>` (the last used sequence number) and `snapshot:<kind>`;
  - `journal`: keyPath `client_id`, with an index on `[kind, seq]`.

  Taking the next sequence number and adding the journal row happen in **one** IndexedDB transaction, so a number is never used twice and never lost (FR-009). On every snapshot, the terminal sets `seq = max(local seq, snapshot.last_seq)` (spec edge case: storage wiped).
- **Alternatives**: localStorage is synchronous, small and not transactional. A service-worker Background Sync was rejected: it is not available on all Android POS browsers, and the page is open while the terminal is in use anyway.

## R8. Sync triggers and the online path

- **Decision**: A hook `useOfflineTerminal(kind, device)` owns the cycle **sync, then refresh**. It runs:
  - at start-up;
  - on the browser's `online` event;
  - every 5 minutes;
  - after each queued tap when the browser reports it is online;
  - on the "Sync now" button.

  A module-level promise makes sure only one cycle runs at a time. Batches of 100 are sent until the queue is empty or a request fails.
- **Charging**: When the browser reports it is online, the terminal charges online exactly as before. If the request fails with `NETWORK` (no answer), the terminal decides the same tap offline with the **same client id** (FR-006, spec US1 scenario 5). If offline rules accept it, it is queued; if not, it is refused on screen, and any charge that did reach the server stays visible to admins. When the browser reports it is offline, the terminal decides offline directly.
- **Lookup offline**: The preview (name, balance, remaining today) is built from the snapshot plus the journal.

## R9. Testing the terminal's offline logic

- **Decision**: The offline decision rules live in a pure module, `frontend/src/lib/offline/decide.ts`, with no DOM, React or IndexedDB. They are tested with Node's built-in runner (`node --test`, Node 24 strips TypeScript types natively). `package.json` gets `"test": "node --test src/**/*.test.ts"`, and `tsconfig.json` gets `allowImportingTsExtensions` (allowed with `noEmit`), so tests can import `./decide.ts`.
- **Rationale**: Principle VI requires test-first sync logic. This adds no packages, which keeps with Principle VII.

## R10. Administration

- **Decision**:
  - `GET/PUT /admin/offline-limits`;
  - `PUT /admin/cards/{id}/offline-limits`;
  - `GET /admin/devices/sync`: per device, last refresh, last sync, reported queue, max seq, gaps (capped at 50 listed), rejected count, open exceptions, and a `lagging` flag (reported queue > 0 and last sync older than 24 h);
  - `GET /admin/offline/exceptions` and `POST /admin/offline/exceptions/{id}/review`;
  - `GET /admin/offline/rejections`;
  - `GET /admin/students/negative-balances`.

  Gaps come from `generate_series(1, max_seq)` minus the union of received seqs for the device.
- **UI**: A new admin page `/admin/terminals` shows sync status, exceptions and rejections, with the default limits at the top. The student page gets the per-card override and shows a negative balance as "owed". The sale and ride lists get an "offline" badge.
