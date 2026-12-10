# Data Model: Mobile-Money Top-ups and Guardian Portal

Migration `0002_topups` builds on `0001`.

## journal_entries (changed)

- `ck_journal_entries_type` now allows `'DEV_CREDIT','POCKET_TRANSFER','REVERSAL','TOPUP'`.
- A TOPUP entry has two postings: TOPUP_CLEARING −amount and STUDENT_MEALS or STUDENT_TRANSIT +amount.
- Its idempotency key is `topup:<order_reference>`.

## topups (new)

| Column | Type | Rules |
| --- | --- | --- |
| id | uuid PK | |
| guardian_id | uuid FK guardians | not null; the guardian who started it |
| student_id | uuid FK students | not null |
| pocket | varchar(10) | `MEALS` or `TRANSIT` |
| amount | bigint | CHECK `amount > 0`; the configured min and max are enforced in the service |
| payer_phone | varchar(13) | normalised `+255XXXXXXXXX` |
| provider | varchar(20) | `CLICKPESA` or `MOCK` |
| order_reference | varchar(20) | unique; `^[A-Z0-9]{1,20}$` (CHECK) |
| status | varchar(10) | `PENDING`, `SUCCEEDED`, `FAILED` or `EXPIRED` (CHECK) |
| provider_reference | varchar(100) | nullable; the provider's payment id |
| provider_status | varchar(20) | nullable; the last raw provider status |
| failure_reason | varchar(300) | nullable |
| idempotency_key | varchar(100) | unique; from the `Idempotency-Key` header |
| request_hash | char(64) | SHA-256 of guardian, student, pocket, amount and payer |
| journal_entry_id | uuid FK journal_entries | unique, nullable |
| created_at / updated_at | timestamptz | `updated_at` is set on every change |

Constraints:
- `ck_topups_entry_iff_succeeded`: `(status = 'SUCCEEDED') = (journal_entry_id IS NOT NULL)`
- Index on `(status, created_at)` for the admin list, and an index on `(student_id, created_at)`.

### State machine

```text
           initiate ok / PROCESSING
PENDING ────────────────────────────── (stays)
  │  success (amount matches)          → SUCCEEDED   (posts TOPUP entry)   [terminal]
  │  failure / provider error          → FAILED
  │  success, amount ≠ top-up amount   → FAILED (AMOUNT_MISMATCH)          [terminal]
  │  refresh after 30 min, not success → EXPIRED
FAILED (not mismatch) / EXPIRED
  │  late success (amount matches)     → SUCCEEDED   (money was taken; credit once)
```

Updates to `topups` are allowed. It is an operational record, not the ledger. Money only ever moves through `journal_entries` and `postings`, which stay append-only.

## guardian_otps (new)

| Column | Type | Rules |
| --- | --- | --- |
| id | uuid PK | |
| guardian_id | uuid FK guardians | not null |
| phone | varchar(13) | normalised; indexed with `created_at` for rate limiting |
| code_hash | char(64) | HMAC-SHA256(AUTH_SECRET, `phone:code`) |
| expires_at | timestamptz | created_at + 5 min |
| attempts | int | default 0; locked when it reaches 5 |
| consumed_at | timestamptz | nullable; set on successful verify |
| created_at | timestamptz | |

Verification uses the newest unconsumed, unexpired code for the phone, inside `FOR UPDATE`.

## Guardian session (not stored)

A JWT signed with HS256 using `AUTH_SECRET`. Claims: `sub` (guardian id), `iat` and `exp` (12 h). `typ="guardian"`.

## Settings (new)

| Name | Default |
| --- | --- |
| `AUTH_SECRET` | dev placeholder; must be set outside dev |
| `TOPUP_MIN` / `TOPUP_MAX` | 1000 / 500000 |
| `TOPUP_PENDING_TIMEOUT_MIN` | 30 |
| `OTP_TTL_MIN`, `OTP_MAX_ATTEMPTS`, `OTP_MAX_REQUESTS`, `OTP_WINDOW_MIN` | 5, 5, 3, 10 |
| `SESSION_TTL_HOURS` | 12 |
| `CLICKPESA_BASE_URL` | `https://api.clickpesa.com` |
| `CLICKPESA_CLIENT_ID`, `CLICKPESA_API_KEY`, `CLICKPESA_CHECKSUM_KEY` | empty, which selects the mock |
