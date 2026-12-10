# API Contract: Canteen Point of Sale

The base URL is `http://localhost:8010`. Errors use the Phase 1 shape: `{"detail": "...", "code": "..."}`, and some carry extra fields (noted below). Amounts are integer TZS. Timestamps are in `+03:00`.

New error codes:

| Code | HTTP | When |
| --- | --- | --- |
| `DEVICE_UNAUTHORISED` | 401 | missing or bad signature headers, unknown or revoked device, reused nonce |
| `DEVICE_CLOCK_SKEW` | 401 | the timestamp is more than 300 s from server time |
| `CARD_UNKNOWN` | 404 | no card with this UID |
| `CARD_BLOCKED` | 409 | the card is BLOCKED or REPLACED |
| `WRONG_SCHOOL` | 403 | the card's student is not at the canteen's school |
| `ITEM_NOT_ALLOWED` | 409 | an item has an allergen marked for the student. Extra field `menu_item_id`; the allergen is never named |
| `ITEM_UNAVAILABLE` | 409 | the item is inactive or belongs to another canteen. Extra field `menu_item_id` |
| `NO_MEAL_SESSION` | 409 | a meal item outside every session |
| `MEAL_ALREADY_TAKEN` | 409 | more than one meal in this session today |
| `DAILY_LIMIT_EXCEEDED` | 409 | the sale would exceed the effective daily limit. Extra field `remaining_today` |
| `SESSION_OVERLAP` | 422 | the session overlaps another session of the canteen |
| `ALREADY_VOIDED` | 409 | the sale is already voided |

Existing codes reused: `INSUFFICIENT_FUNDS` 409, `IDEMPOTENCY_CONFLICT` 409, `NOT_FOUND` 404, `VALIDATION` 422, `UNAUTHENTICATED` 401.

## Terminal (signed)

Every `/terminal/...` request carries:

| Header | Value |
| --- | --- |
| `X-Device-Id` | device uuid |
| `X-Timestamp` | Unix seconds |
| `X-Nonce` | 16–64 characters from `[A-Za-z0-9-]`, unique per request (a random UUID) |
| `X-Signature` | lowercase hex HMAC-SHA256(secret, `METHOD\nPATH\nTIMESTAMP\nNONCE\nsha256hex(body)`) |

`PATH` is the URL path without the query string, such as `/terminal/canteen/sales`. A GET hashes the empty string. The body is signed exactly as sent.

### GET /terminal/canteen/menu
**200**
```json
{
  "canteen": {"id": "uuid", "name": "Mlimani Canteen"},
  "device": {"id": "uuid", "label": "Counter 1"},
  "current_session": {"code": "LUNCH", "start_time": "12:00", "end_time": "14:00"} | null,
  "sessions": [{"code": "BREAKFAST", "start_time": "07:00", "end_time": "08:30"}],
  "items": [{"id": "uuid", "name": "Wali maharage", "price": 1500, "is_meal": true}],
  "server_time": "2026-12-10T12:05:00+03:00"
}
```
Only active items are listed. Allergen tags are not sent to the terminal.

### POST /terminal/canteen/lookup
Body: `{"card_uid": "04:A2:3B:1C:55:80"}`

**200**
```json
{
  "first_name": "Asha", "class_name": "Std 5",
  "meals_balance": 5000,
  "daily_limit": 2000 | null, "spent_today": 0, "remaining_today": 2000 | null,
  "current_session": "LUNCH" | null, "meal_taken_this_session": false
}
```
Errors: `CARD_UNKNOWN`, `CARD_BLOCKED`, `WRONG_SCHOOL`, `VALIDATION` (bad UID).

### POST /terminal/canteen/sales
Headers: `Idempotency-Key: <client_sale_id uuid>` (required).
Body: `{"card_uid": "04A23B1C5580", "items": [{"menu_item_id": "uuid", "qty": 1}]}`. There must be 1–20 lines, each with qty 1–20, and the same item may not appear on two lines.

- **201** `SaleOut` for a new sale.
- **200** `SaleOut` with `replayed: true` for the same key and the same body.
- 409 `IDEMPOTENCY_CONFLICT` for the same key with a different body.
- 4xx with a code from the table above, or `INSUFFICIENT_FUNDS`. Nothing is charged.

`SaleOut`:
```json
{
  "id": "uuid", "client_sale_id": "uuid", "status": "POSTED",
  "student_id": "uuid", "first_name": "Asha",
  "canteen_id": "uuid", "device_id": "uuid", "device_label": "Counter 1",
  "session_code": "LUNCH",
  "items": [{"menu_item_id": "uuid", "name": "Wali maharage", "unit_price": 1500, "is_meal": true, "qty": 1}],
  "total": 1500, "meals_balance_after": 3500,
  "journal_entry_id": "uuid", "void_entry_id": null, "void_reason": null,
  "created_at": "...", "voided_at": null, "replayed": false
}
```

## Admin (unauthenticated until Phase 7, as before)

| Method | Path | Notes |
| --- | --- | --- |
| PUT | `/schools/{id}/meal-limit` | `{"daily_meal_limit": 3000 \| null}` → School. 404 for an unknown school |
| POST | `/admin/canteens` | `{"school_id","name"}` → 201 Canteen |
| GET | `/admin/canteens?school_id=` | `[Canteen]` |
| GET | `/admin/canteens/{id}` | Canteen with `sessions`, `items` (incl. inactive and allergens) and `devices` |
| POST | `/admin/canteens/{id}/sessions` | `{"code","start_time","end_time"}` → 201. 422 `SESSION_OVERLAP` or `VALIDATION`. 409 `DUPLICATE` for a repeated code |
| PATCH | `/admin/sessions/{id}` | partial `{"start_time","end_time"}` → 200, with the same overlap check |
| DELETE | `/admin/sessions/{id}` | 204 |
| POST | `/admin/canteens/{id}/items` | `{"name","price","is_meal","allergens":[...]}` → 201. A price ≤ 0, a fraction or an unknown allergen gives 422 |
| PATCH | `/admin/items/{id}` | partial `{"name","price","is_meal","allergens","active"}` → 200 |
| POST | `/admin/canteens/{id}/devices` | `{"label"}` → **201** `{"device": Device, "secret": "<64 hex>"}`. **The secret is returned only here** |
| GET | `/admin/devices?canteen_id=` | `[Device]` (`id, kind, canteen_id, label, status, created_at, last_seen_at, revoked_at`) and never a secret |
| POST | `/admin/devices/{id}/revoke` | 200 Device. Repeating it on a revoked device returns 200 (idempotent) |
| GET | `/admin/sales?canteen_id=&date=YYYY-MM-DD&status=&page=&page_size=` | `{"items": [SaleOut + student_name], "page", "page_size", "total"}`, newest first |
| POST | `/admin/sales/{id}/void` | Header `Idempotency-Key`; body `{"reason": "1-300 chars"}` → 200 SaleOut (VOIDED). The key becomes the reversal's ledger key. Repeating the same key returns the same result. A different key on a voided sale gives 409 `ALREADY_VOIDED`. The same key used before for a different request gives 409 `IDEMPOTENCY_CONFLICT` |

## Guardian portal (Bearer token, linked students only, others get 404)

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/me/students/{id}/canteen-settings` | `{"allergens": ["PEANUT"], "guardian_daily_meal_limit": 2000 \| null, "school_daily_meal_limit": 3000 \| null, "effective_daily_meal_limit": 2000 \| null, "allergen_options": [ALLERGENS]}` |
| PUT | `/me/students/{id}/allergens` | `{"allergens": ["PEANUT","MILK"]}` replaces the set and returns the settings. An unknown value gives 422 |
| PUT | `/me/students/{id}/meal-limit` | `{"daily_meal_limit": 2000 \| null}` returns the settings. A value ≤ 0 or a fraction gives 422 |

## Dev only (`APP_ENV=dev`)

| Method | Path | Notes |
| --- | --- | --- |
| POST | `/dev/canteen/seed` | `{"school_id"}` creates a canteen (if none) with BREAKFAST 06:00–09:00 and LUNCH 11:00–15:00, four items (two meals, a peanut snack and a juice) and one device. → 201 `{"canteen", "device", "secret"}` |

## Statement

Meal purchases appear in the existing student statement with `entry_type: "MEAL_PURCHASE"` and the description `"Canteen: <canteen name>"`. Voids appear as `REVERSAL`.
