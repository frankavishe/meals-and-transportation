# Data Model: 003-canteen-pos

Conventions from Phase 1: UUID ids, `timestamptz` timestamps with default `now()`, money as `BIGINT` TZS. Migration `0003_canteen`.

Allergen list (constant `ALLERGENS`): `PEANUT, TREE_NUT, MILK, EGG, FISH, SHELLFISH, WHEAT, SOY, SESAME`.

## Changed tables

### schools
| column | type | rules |
| --- | --- | --- |
| daily_meal_limit | BIGINT | nullable; CHECK `> 0` when set. The school default daily canteen limit. |

### students
| column | type | rules |
| --- | --- | --- |
| guardian_daily_meal_limit | BIGINT | nullable; CHECK `> 0` when set. Set by any linked guardian; the last write wins. |

### journal_entries
`ck_journal_entries_type` becomes `entry_type IN ('DEV_CREDIT','POCKET_TRANSFER','REVERSAL','TOPUP','MEAL_PURCHASE')`.

## New tables

### canteens
| column | type | rules |
| --- | --- | --- |
| id | uuid PK | |
| school_id | FK schools | not null |
| name | text | not null, 1–200 characters; unique (school_id, name) |
| created_at | timestamptz | |

### meal_sessions
| column | type | rules |
| --- | --- | --- |
| id | uuid PK | |
| canteen_id | FK canteens | not null |
| code | text | CHECK `code ~ '^[A-Z_]{2,20}$'`; unique (canteen_id, code) |
| start_time | time | not null |
| end_time | time | not null; CHECK `start_time < end_time` (no crossing midnight) |

Overlap within one canteen is refused by the service (`SESSION_OVERLAP`). Sessions are edited or deleted only by an admin; past sales keep their `session_code` text.

### menu_items
| column | type | rules |
| --- | --- | --- |
| id | uuid PK | |
| canteen_id | FK canteens | not null |
| name | text | not null, 1–100 characters |
| price | BIGINT | not null, CHECK `price > 0` |
| is_meal | boolean | not null, default false |
| allergens | text[] | not null, default `{}`; CHECK `allergens <@ ARRAY[<ALLERGENS>]::text[]` |
| active | boolean | not null, default true |
| created_at, updated_at | timestamptz | |

Items are deactivated instead of deleted, because sale items reference them.

### student_allergens
| column | type | rules |
| --- | --- | --- |
| student_id | FK students | PK part |
| allergen | text | PK part; CHECK `allergen IN (<ALLERGENS>)` |

A guardian PUT replaces the full set.

### devices
| column | type | rules |
| --- | --- | --- |
| id | uuid PK | also the secret derivation input |
| kind | text | CHECK `kind IN ('CANTEEN')` (extended in 004) |
| canteen_id | FK canteens | not null for CANTEEN (CHECK `kind <> 'CANTEEN' OR canteen_id IS NOT NULL`) |
| label | text | not null, 1–100 characters (e.g. "Counter 1") |
| status | text | CHECK `status IN ('ACTIVE','REVOKED')`, default ACTIVE |
| created_at | timestamptz | |
| last_seen_at | timestamptz | nullable |
| revoked_at | timestamptz | nullable |

No secret column (research R2).

State transitions:
```
ACTIVE ──revoke──▶ REVOKED   (final)
```

### device_nonces
| column | type | rules |
| --- | --- | --- |
| device_id | FK devices | PK part |
| nonce | text | PK part, 16–64 characters |
| created_at | timestamptz | index; rows older than 10 min are pruned |

### sales
| column | type | rules |
| --- | --- | --- |
| id | uuid PK | |
| device_id | FK devices | not null |
| canteen_id | FK canteens | not null |
| student_id | FK students | not null |
| card_id | FK cards | not null |
| client_sale_id | uuid | not null; unique (device_id, client_sale_id) |
| request_hash | text | not null, sha256 hex |
| total | BIGINT | not null, CHECK `total > 0` |
| session_code | text | nullable (snack-only sale outside sessions) |
| status | text | CHECK `status IN ('POSTED','VOIDED')`, default POSTED |
| journal_entry_id | FK journal_entries | not null, unique |
| void_entry_id | FK journal_entries | nullable, unique; CHECK `(status = 'VOIDED') = (void_entry_id IS NOT NULL)` |
| void_reason | text | nullable, ≤ 300 characters |
| created_at | timestamptz | |
| voided_at | timestamptz | nullable |

Indexes: `(student_id, created_at)` for "today's sales", `(canteen_id, created_at)` for the admin list.

Like `topups`, this is an operational record. Money moves only through the ledger entries it links to.

State transitions:
```
POSTED ──void(reason)──▶ VOIDED   (final; a REVERSAL entry credits the pocket back)
```

### sale_items
| column | type | rules |
| --- | --- | --- |
| id | bigserial PK | |
| sale_id | FK sales | not null, index |
| menu_item_id | FK menu_items | not null |
| name | text | snapshot at sale time |
| unit_price | BIGINT | snapshot, > 0 |
| is_meal | boolean | snapshot |
| qty | integer | CHECK `qty BETWEEN 1 AND 20` |

`sales.total = Σ unit_price × qty`, checked by the service.

## Ledger

`MEAL_PURCHASE` of N: `STUDENT_MEALS −N`, `MERCHANT_PAYABLE +N`. Its key is `meal:<device_id>:<client_sale_id>`.
A void is a `REVERSAL` of that entry through `reverse_entry(commit=False)`, whose ledger key is the admin's `Idempotency-Key` header, as in the existing `/ledger` reversal API. Its postings are `STUDENT_MEALS +N`, `MERCHANT_PAYABLE −N`. On a sale that is already VOIDED, a request whose key equals the void entry's `idempotency_key` is a replay that returns the sale. Any other key gives `ALREADY_VOIDED`.

## Derived values

- **Effective daily limit** = min(non-null of `schools.daily_meal_limit`, `students.guardian_daily_meal_limit`), or none.
- **Spent today** = Σ `sales.total` where student matches, `status = 'POSTED'`, and `created_at` is on or after today 00:00 Dar.
- **Meal taken this session** = Σ `sale_items.qty` where `is_meal`, the sale is POSTED and today, and `session_code` = the current session > 0.
- **Current session** = the canteen's session with `start_time <= now_local::time < end_time`.
