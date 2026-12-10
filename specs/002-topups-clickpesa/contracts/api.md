# API Contract: Top-ups and Guardian Portal

The base URL is `http://localhost:8010`. Errors use the Phase 1 shape: `{"detail": "...", "code": "..."}`. Amounts are integer TZS. Timestamps are in `+03:00`.

New error codes:

| Code | HTTP |
| --- | --- |
| `UNAUTHENTICATED` | 401 |
| `OTP_INVALID` | 401 |
| `OTP_RATE_LIMITED` | 429 |
| `TOPUP_LIMIT` | 422 |
| `PROVIDER_ERROR` | 502 (only when no top-up row could be created) |
| `BAD_SIGNATURE` | 401 |

## Auth

### POST /auth/otp/request
Body: `{"phone": "0712345678"}`. The response is **202** `{"sent": true, "dev_code": "123456" | null}`. It is the same for unknown phones, which get `dev_code: null`. A fourth request within 10 min returns 429 `OTP_RATE_LIMITED`.

### POST /auth/otp/verify
Body: `{"phone": "0712345678", "code": "123456"}`.
- On success: **200** `{"token": "<jwt>", "expires_at": "...", "guardian": {"id","name","phone"}}`.
- A wrong code returns 401 `OTP_INVALID`, and each attempt counts. An expired, consumed or locked code, or an unknown phone, also returns 401 `OTP_INVALID`.

## Guardian portal

All guardian routes require `Authorization: Bearer <token>`. A missing or invalid token returns 401 `UNAUTHENTICATED`. A student not linked to the guardian returns 404 `NOT_FOUND`.

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/me` | `{"id","name","phone"}` |
| GET | `/me/students` | `[StudentSummary]` (Phase 1 shape: balances, active card) |
| GET | `/me/students/{id}` | `StudentSummary` |
| GET | `/me/students/{id}/statement?pocket=MEALS&from=&to=&page=&page_size=` | Phase 1 `StatementPage` |
| POST | `/me/transfers` | Body `{"student_id","from_pocket","to_pocket","amount"}`. Requires `Idempotency-Key`. Returns 201 or 200 (replay) with `EntryOut`. The guardian comes from the token, so authorisation is implicit. |
| POST | `/me/topups` | see below |
| GET | `/me/topups?student_id=` | `[TopUpOut]`, newest first, the guardian's own top-ups only |
| GET | `/me/topups/{id}` | `TopUpOut` |
| POST | `/me/topups/{id}/refresh` | Polls the provider and applies the result or expiry. Returns `TopUpOut`. |

### POST /me/topups
Headers: `Idempotency-Key` (required).
Body: `{"student_id": uuid, "pocket": "MEALS"|"TRANSIT", "amount": 5000, "payer_phone": "0712345678"}`

Responses:
- **201** `TopUpOut` for a new top-up, usually `PENDING`, or `FAILED` if the provider refused it.
- **200** `TopUpOut` with `replayed: true` when the same key and payload are sent again.
- 409 `IDEMPOTENCY_CONFLICT` when the same key comes with a different payload.
- 422 `TOPUP_LIMIT` when the amount is outside 1,000 to 500,000. 422 `VALIDATION` for a bad phone or pocket.
- 404 when the student is not linked to the guardian.

`TopUpOut`:
```json
{
  "id": "uuid", "student_id": "uuid", "student_name": "Asha Juma", "guardian_id": "uuid",
  "pocket": "MEALS", "amount": 5000, "payer_phone": "+255712345678",
  "provider": "MOCK", "order_reference": "KM1A2B3C4D5E6F7A8B9C",
  "status": "PENDING", "provider_reference": null, "failure_reason": null,
  "journal_entry_id": null, "created_at": "...", "updated_at": "...", "replayed": false
}
```

## Webhook

### POST /webhooks/clickpesa
The body uses ClickPesa's format: `{"event": "PAYMENT RECEIVED"|"PAYMENT FAILED", "data": {...}, "checksum": "<hex>", "checksumMethod": "..."}`. The checksum may sit at the top level or inside `data`; both are accepted, and it is computed over the object it sits in, minus the checksum fields.

The handler works through these cases in order:
1. A missing or invalid checksum returns **401** `BAD_SIGNATURE`, and nothing changes.
2. For a valid checksum and a known `data.orderReference`, the result is applied and the route returns **200** `{"ok": true, "status": "<top-up status>"}`. Duplicates also return 200.
3. For a valid checksum and an unknown order reference, the route returns **200** `{"ok": true, "status": "IGNORED"}` and logs a warning.
4. Other events, such as payouts, return **200** `{"ok": true, "status": "IGNORED"}`.

## Admin

### GET /admin/topups?status=&page=&page_size=
Returns `{"items": [TopUpOut + guardian_name], "page", "page_size", "total"}`, newest first. The endpoint is read-only and unauthenticated until Phase 7, the same as the other admin routes.

## Dev only (`APP_ENV=dev`, 404 otherwise)

### POST /dev/topups/{id}/simulate
Body: `{"outcome": "SUCCESS"|"FAILED", "amount": int|null, "message": str|null}`. `amount` defaults to the top-up amount, and `message` defaults to "Insufficient balance".

This builds a mock-signed webhook and runs it through the same handler as `/webhooks/clickpesa`. It only works when the active provider is the mock, and returns 409 otherwise. The response is the same as the webhook route's.
