# API Contract: 001-core-ledger

Base: `http://localhost:8010`. JSON. Amounts are integers (TZS). Timestamps ISO-8601 in +03:00.
Errors: `{"detail": "<message>", "code": "<CODE>"}`.

| Code | HTTP |
| --- | --- |
| NOT_FOUND | 404 |
| VALIDATION | 422 |
| INSUFFICIENT_FUNDS | 409 |
| IDEMPOTENCY_CONFLICT | 409 |
| ALREADY_REVERSED / NOT_REVERSIBLE | 409 |
| CARD_UID_TAKEN / ACTIVE_CARD_EXISTS / INVALID_CARD_TRANSITION | 409 |
| GUARDIAN_NOT_AUTHORISED | 403 |
| DUPLICATE (school name, guardian phone) | 409 |

## Schools
- `POST /schools` `{name, location?}` → 201 School
- `GET /schools` → School[]

## Guardians
- `POST /guardians` `{name, phone}` → 201 Guardian (phone normalised)
- `GET /guardians?phone=` → Guardian[]

## Students
- `POST /students` `{school_id, full_name, class_name, guardian_ids: [uuid, ...≥1]}` → 201 StudentDetail
- `GET /students?school_id=&q=` → StudentSummary[] `{id, full_name, class_name, school_id, school_name, active_card_uid|null, balances:{meals, transit}}`
- `GET /students/{id}` → StudentDetail `{..., guardians[], cards[], balances:{meals, transit}}`
- `GET /students/{id}/balances` → `{meals: int, transit: int}`
- `GET /students/{id}/statement?pocket=MEALS|TRANSIT&from=YYYY-MM-DD&to=YYYY-MM-DD&page=1&page_size=20`
  → `{items:[{entry_id, created_at, entry_type, description, amount, balance_after}], page, page_size, total}`

## Cards
- `POST /students/{id}/cards` `{nfc_uid}` → 201 Card
- `GET /cards/{nfc_uid}` → `{id, nfc_uid, status, student_id, student_name}`
- `POST /cards/{card_id}/block` → Card
- `POST /cards/{card_id}/unblock` → Card
- `POST /cards/{card_id}/replace` `{new_nfc_uid}` → 201 `{old: Card, new: Card}`

## Ledger
All money writes require header `Idempotency-Key: <1..100 chars>` (missing → 422).
Response `Entry`: `{id, entry_type, description, created_at, reverses_entry_id, postings:[{account_id, account_kind, amount}], replayed: bool}`. 201 on first, 200 on replay.

- `POST /ledger/transfers` `{student_id, from_pocket, to_pocket, amount, guardian_id, guardian_authorised: true}` → Entry
- `POST /ledger/entries/{entry_id}/reverse` `{reason}` → Entry
- `GET /ledger/entries/{entry_id}` → Entry
- `GET /ledger/trial-balance` → `{accounts_total: 0, by_kind: {KIND: int}}` (SC-005 check)

## Dev (only when `APP_ENV=dev`; else 404)
- `POST /dev/credit` `{student_id, pocket, amount, description?}` + `Idempotency-Key` → Entry
