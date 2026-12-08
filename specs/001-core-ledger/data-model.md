# Data Model: 001-core-ledger

All ids are UUID (server-generated). All timestamps `timestamptz`, default `now()`.
Money is `BIGINT` TZS.

## schools
| column | type | rules |
| --- | --- | --- |
| id | uuid PK | |
| name | text | not null, 1–200 chars, unique |
| location | text | nullable |
| created_at | timestamptz | |

## guardians
| id | uuid PK |
| name | text not null |
| phone | text not null unique, `+255[67]\d{8}` |
| created_at | timestamptz |

## students
| id | uuid PK |
| school_id | FK schools, not null |
| full_name | text not null |
| class_name | text not null (e.g. "Form 2", "Std 5") |
| created_at | timestamptz |

## student_guardians
| student_id FK | guardian_id FK | PK(student_id, guardian_id) |

Enrolment requires ≥1 guardian.

## cards
| column | type | rules |
| --- | --- | --- |
| id | uuid PK | |
| nfc_uid | text unique | uppercase hex, 8–20 chars, normalised (strip `:`/spaces) |
| student_id | FK students | not null |
| status | text | CHECK IN ('ACTIVE','BLOCKED','REPLACED') |
| replaces_card_id | FK cards | nullable |
| issued_at, updated_at | timestamptz | |

Partial unique index: `(student_id) WHERE status = 'ACTIVE'`.

State transitions:
```
ACTIVE ──block──▶ BLOCKED ──unblock──▶ ACTIVE  (only if student has no other ACTIVE card)
ACTIVE|BLOCKED ──replace(new_uid)──▶ REPLACED   (final) + new card ACTIVE
```

## accounts
| column | type | rules |
| --- | --- | --- |
| id | uuid PK | |
| kind | text | CHECK IN ('STUDENT_MEALS','STUDENT_TRANSIT','TOPUP_CLEARING','MERCHANT_PAYABLE','OPERATOR_PAYABLE') |
| student_id | FK students | required iff kind starts with STUDENT_ (CHECK) |
| created_at | timestamptz | |

Unique `(student_id, kind)` for student pockets; partial unique `(kind) WHERE student_id IS NULL` (one of each system account, seeded by migration).

`accounts` rows are never updated; row is used as the lock target (`FOR UPDATE`).

## journal_entries (append-only)
| column | type | rules |
| --- | --- | --- |
| id | uuid PK | |
| entry_type | text | CHECK IN ('DEV_CREDIT','POCKET_TRANSFER','REVERSAL') — extended in later phases |
| description | text | |
| idempotency_key | text unique not null | 1–100 chars |
| request_hash | text not null | sha256 hex |
| reverses_entry_id | FK journal_entries | nullable, UNIQUE |
| created_at | timestamptz | |

## postings (append-only)
| id | bigserial PK |
| entry_id | FK journal_entries not null |
| account_id | FK accounts not null |
| amount | BIGINT not null, CHECK (amount <> 0) |

Index `(account_id, entry_id)`.

## DB triggers
- `postings_balanced` — deferred constraint trigger: entry's postings sum 0 and count ≥ 2.
- `forbid_mutation` — BEFORE UPDATE/DELETE on journal_entries, postings; BEFORE TRUNCATE.

## Derived values
- Account balance = `COALESCE(SUM(amount),0)` over its postings.
- Statement line = posting joined to entry: `created_at`, `entry_type`, `description`, `amount`, `balance_after` (window SUM ordered by created_at, posting id).

## Sign convention
Positive amount = increases the account balance (credit to a pocket). DEV_CREDIT of N to Meals: `TOPUP_CLEARING −N`, `STUDENT_MEALS +N`.
