# Research: 001-core-ledger

## R1. Enforcing zero-sum entries in PostgreSQL
- **Decision**: `CONSTRAINT TRIGGER ... AFTER INSERT ON postings DEFERRABLE INITIALLY DEFERRED FOR EACH ROW` calling a function that checks `SUM(amount)=0 AND COUNT(*)>=2` for `NEW.entry_id`. Fires at COMMIT, after all postings of the entry are inserted.
- **Rationale**: A CHECK can't span rows; deferral lets the service insert lines one at a time inside one transaction.
- **Alternatives**: Storing postings as an array on the entry (awkward to query balances); checking only in the app (violates Principle II).

## R2. Append-only
- **Decision**: `BEFORE UPDATE OR DELETE` row triggers on `journal_entries` and `postings` raising an exception; also `BEFORE TRUNCATE` statement triggers. Test cleanup recreates the test DB schema per session and uses `TRUNCATE ... ` only after disabling via `session_replication_role = replica` in the test fixture (superuser `kadi` in Docker).
- **Rationale**: DB refuses edits regardless of client.
- **Alternatives**: Revoke privileges from the app role (good later in prod, too heavy for dev now).

## R3. Concurrency and non-negative pockets
- **Decision**: Within a transaction: `SELECT ... FROM accounts WHERE id IN (...) ORDER BY id FOR UPDATE`, then compute balances with `SUM(postings.amount)`, check each student pocket's `balance + delta >= 0`, insert entry + postings, commit. Plus a cached `accounts.balance` column? **No** — balance derived from postings with an index on `(account_id)`; adequate for pilot scale (SC-006) and avoids a mutable column. Revisit with a snapshot table if needed.
- **Rationale**: Row lock on the account serialises writers per pocket; ordered locking avoids deadlocks.
- **Alternatives**: SERIALIZABLE isolation + retry (more retry logic); advisory locks (less explicit).

## R4. Idempotency
- **Decision**: `journal_entries.idempotency_key` UNIQUE + `request_hash` (SHA-256 of canonical JSON of type + postings/params). On replay with equal hash → return stored entry (HTTP 200 with `replayed: true`); different hash → 409. Race between two first-time requests with the same key: the loser hits the unique violation, rolls back, re-reads and applies the same comparison.
- **Alternatives**: Separate idempotency table (needed later for non-ledger writes; not now).

## R5. Reversals
- **Decision**: `reverses_entry_id` UNIQUE (nullable) FK → at most one reversal per entry. Service refuses reversing an entry of type REVERSAL. Reversal is also subject to the non-negative rule (reversing a credit already spent is refused).

## R6. Card uniqueness
- **Decision**: `cards.nfc_uid` UNIQUE (stored uppercase hex without separators); partial unique index `ON cards(student_id) WHERE status='ACTIVE'`. Replace = old → REPLACED + new ACTIVE with `replaces_card_id`, in one transaction.

## R7. Time zone
- **Decision**: Store `timestamptz` (UTC); API returns ISO-8601 with +03:00 by converting with `zoneinfo("Africa/Dar_es_Salaam")`; statement date filters interpret dates in Dar es Salaam time.

## R8. Test database
- **Decision**: `conftest.py` connects to the `postgres` admin DB, drops/creates `kadi_test`, sets `DATABASE_URL` env before importing the app, runs `alembic upgrade head` programmatically. Per-test cleanup: `SET session_replication_role = replica; TRUNCATE ... RESTART IDENTITY CASCADE` then re-seed system accounts. Concurrency tests need real commits, so per-test rollback isn't used.

## R9. Phone normalisation
- **Decision**: Accept `07XXXXXXXX`, `7XXXXXXXX`, `2557XXXXXXXX`, `+2557XXXXXXXX` (also 06x); store `+255XXXXXXXXX`. Simple regex, no library.

## R10. Frontend data access
- **Decision**: Client components with `fetch` via `lib/api.ts` (base URL `NEXT_PUBLIC_API_URL`); idempotency keys from `crypto.randomUUID()` per submit. No state library. Bilingual labels via a flat dictionary `t(key)` showing "English / Kiswahili".
