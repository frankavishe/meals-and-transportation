# API Contract: Offline Terminals and Sync

Terminal endpoints are signed with the 003 device headers (`X-Device-Id`, `X-Timestamp`, `X-Nonce`, `X-Signature`) and are kind-guarded (`CanteenDevice` / `DaladalaDevice`). Errors use the existing shape `{code, detail, ...extra}`.

## Terminal

### GET /terminal/canteen/offline-data → 200

```json
{
  "issued_at": "2026-12-11T09:00:00+03:00",
  "day": "2026-12-11",
  "last_seq": 41,
  "offline_window_hours": 24,
  "menu": { "...": "same shape as GET /terminal/canteen/menu" },
  "cards": [
    { "uid": "04:a2:3b:1c:55:80", "status": "ACTIVE", "first_name": "Asha", "class_name": "Form 2",
      "balance": 3500, "offline_limit": 2000, "daily_limit": 4000, "spent_today": 1500,
      "sessions_used": ["BREAKFAST"], "disallowed_item_ids": ["..."] },
    { "uid": "04:ff:00:00:00:01", "status": "BLOCKED" }
  ]
}
```

Side effect: `devices.last_refresh_at = now`.

### GET /terminal/daladala/offline-data → 200

```json
{
  "issued_at": "...", "day": "2026-12-11", "last_seq": 7, "offline_window_hours": 24,
  "route": { "...": "same shape as GET /terminal/daladala/route" },
  "cards": [
    { "uid": "...", "status": "ACTIVE", "first_name": "Juma", "balance": 1200, "offline_limit": 1000,
      "ride_cap": 4, "spend_cap": null, "rides_today": 1, "spent_today": 300,
      "last_ride_at": "2026-12-11T07:10:00+03:00",
      "pass": { "id": "...", "valid_from": "2026-12-08", "valid_to": "2026-12-14" } }
  ]
}
```

A vehicle without a usable route gets `route.route = null`, and the terminal refuses taps.

### POST /terminal/canteen/sync → 200

Request:
```json
{
  "queue_length": 3,
  "taps": [
    { "client_id": "uuid", "seq": 42, "tapped_at": "2026-12-11T12:31:05+03:00",
      "snapshot_issued_at": "2026-12-11T12:20:00+03:00",
      "card_uid": "04:a2:3b:1c:55:80",
      "items": [ { "menu_item_id": "uuid", "qty": 1, "unit_price": 1500 } ] }
  ]
}
```

Validation:
- **422 for the whole request** applies to the envelope only: `taps` length 0–100; seqs strictly increasing; `queue_length >= len(taps)`; each tap has `client_id`, `seq >= 1`, `tapped_at` and `snapshot_issued_at`.
- **Per tap**: a tap whose contents are invalid gets `REJECTED VALIDATION` and is stored, so one bad tap never blocks the queue. Invalid contents include a card UID in the wrong format, `qty` outside 1–20, `unit_price` outside 1..max_amount, lines outside 1–20, or a repeated item.

### POST /terminal/daladala/sync → 200

Each tap has `client_id`, `seq`, `tapped_at`, `snapshot_issued_at`, `card_uid`, `route_id`, `boarding_seq`, `alighting_seq | null`, `fare` (≥ 0) and `pass_id | null`. `fare = 0` requires `pass_id`, and `pass_id` requires `fare = 0`; otherwise the tap is `REJECTED VALIDATION`.

### Sync response (both kinds)

```json
{
  "synced_at": "...",
  "results": [
    { "client_id": "uuid", "seq": 42, "outcome": "POSTED", "id": "sale-or-ride-uuid", "exceptions": [] },
    { "client_id": "uuid", "seq": 43, "outcome": "POSTED_WITH_EXCEPTION", "id": "...",
      "exceptions": ["OFFLINE_LIMIT_EXCEEDED"] },
    { "client_id": "uuid", "seq": 44, "outcome": "DUPLICATE", "id": "...", "exceptions": [] },
    { "client_id": "uuid", "seq": 45, "outcome": "REJECTED", "code": "CARD_UNKNOWN",
      "detail": "Card not recognised" }
  ]
}
```

- `DUPLICATE`: the reference is already recorded from this device, online or offline. `exceptions` repeats the stored exception codes, if any.
- A repeated rejected tap returns the stored `REJECTED` result.
- Side effects: `devices.last_sync_at = now` and `devices.reported_queue_length = queue_length − len(taps)`, the number still waiting after this batch.
- A revoked device, or a bad signature, gets 401 for the whole request (FR-019).

## Admin

### GET /admin/offline-limits → 200
`{"meals": 2000, "transit": 1000}`

### PUT /admin/offline-limits → 200
Body `{"meals": int >= 0, "transit": int >= 0}`, both required. Values above max_amount get 422.

### PUT /admin/cards/{card_id}/offline-limits → 200
Body `{"meals": int >= 0 | null, "transit": int >= 0 | null}` (null clears the override). Returns the card with `offline_limit_meals`, `offline_limit_transit`, `effective_offline_limit_meals` and `effective_offline_limit_transit`. An unknown card gets 404.

### GET /admin/devices/sync?kind= → 200
```json
[ { "id": "...", "kind": "CANTEEN", "label": "...", "status": "ACTIVE", "place": "Main canteen",
    "last_seen_at": "...", "last_refresh_at": "...", "last_sync_at": "...",
    "reported_queue_length": 0, "max_seq": 45, "gaps": [3], "gap_count": 1,
    "rejected_count": 1, "open_exceptions": 2, "lagging": false } ]
```
`gaps` lists at most 50 numbers, and `gap_count` is the full count.

### GET /admin/offline/exceptions?device_id=&day=&status=OPEN|REVIEWED&page=&page_size= → 200
`{items: [{id, device_id, device_label, kind: "SALE"|"RIDE", sale_id, ride_id, student_id, student_name, amount, tapped_at, synced_at, codes, status, note, reviewed_at, record_status}], page, page_size, total}`, newest first. `record_status` is the sale's or ride's POSTED/VOIDED.

### POST /admin/offline/exceptions/{id}/review → 200
Body `{"note": "1..300 chars"}`. A second review gets 409 `ALREADY_REVIEWED`.

### GET /admin/offline/rejections?device_id=&day=&page=&page_size= → 200
`{items: [{id, device_id, device_label, client_id, seq, tapped_at, code, detail, payload, created_at}], page, page_size, total}`

### GET /admin/students/negative-balances → 200
`[{student_id, full_name, school_id, class_name, meals, transit}]` for students with any pocket below 0, most owed first.

## Changed responses

- Admin sale and ride list items and views gain `offline`, `device_seq`, `synced_at` and `device_tapped_at`.
- Card responses gain `offline_limit_meals` and `offline_limit_transit`.
- Balances may be negative wherever they are shown (lookup, guardian, admin, statement).

## New error codes

- `ALREADY_REVIEWED`: 409.
- `PASS_UNKNOWN`: 422, used only inside sync results.
