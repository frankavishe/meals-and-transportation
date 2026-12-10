# API Contract: Daladala Fares

The base URL is `http://localhost:8010`. Errors use the Phase 1 shape `{"detail": "...", "code": "..."}`, some with extra fields (noted below). Amounts are integer TZS. Timestamps are in `+03:00`, and dates are `YYYY-MM-DD` in Dar es Salaam.

New error codes:

| Code | HTTP | When |
| --- | --- | --- |
| `STAGE_INVALID` | 422 | a stage seq is not on the route, the two stages are the same, or a STAGE route has no destination |
| `NO_ROUTE` | 409 | the vehicle has no route, the vehicle or route is inactive, or the route has no fare |
| `RECENT_TAP` | 409 | the same card paid on this vehicle in the last 120 s. Extra field `ride_id` |
| `PASS_ACTIVE` | 409 | a pass for the same student and route overlaps the new one |
| `NO_PASS_PRICE` | 409 | the route offers no weekly pass |

Existing codes reused:
- `DEVICE_UNAUTHORISED` 401, also for a device of the wrong kind, and `DEVICE_CLOCK_SKEW` 401;
- `CARD_UNKNOWN` 404 and `CARD_BLOCKED` 409;
- `DAILY_LIMIT_EXCEEDED` 409, with extra fields `cap` (`"RIDES"` or `"SPEND"`) and `remaining_today`;
- `INSUFFICIENT_FUNDS` 409, `IDEMPOTENCY_CONFLICT` 409, `ALREADY_VOIDED` 409, `DUPLICATE` 409, `NOT_FOUND` 404, `VALIDATION` 422 and `UNAUTHENTICATED` 401.

## Terminal (signed, DALADALA devices only)

The headers and signature are the same as in `specs/003-canteen-pos/contracts/api.md` (the "Terminal (signed)" section). A CANTEEN device calling these routes, or a DALADALA device calling `/terminal/canteen/...`, gets 401 `DEVICE_UNAUTHORISED`.

### GET /terminal/daladala/route
**200**
```json
{
  "device": {"id": "uuid", "label": "T123ABC conductor"},
  "vehicle": {"id": "uuid", "plate": "T123ABC"},
  "operator": {"id": "uuid", "name": "Kimara Posta SACCO"},
  "conductor": {"name": "Juma"} | null,
  "route": {
    "id": "uuid", "latra_code": "R-101", "origin": "Kimara", "destination": "Posta",
    "fare_kind": "STAGE",
    "stages": [{"seq": 1, "name": "Kimara"}, {"seq": 2, "name": "Ubungo"}, {"seq": 3, "name": "Magomeni"}, {"seq": 4, "name": "Posta"}],
    "bands": [{"stages": 1, "student_fare": 200}, {"stages": 2, "student_fare": 300}, {"stages": 3, "student_fare": 400}]
  } | null,
  "server_time": "2026-12-10T07:05:00+03:00"
}
```
`route` is null when the vehicle has no active route with a fare. The terminal then shows "no route assigned". Adult fares are not sent to the terminal.

### POST /terminal/daladala/lookup
Body: `{"card_uid": "04:A2:3B:1C:55:80", "boarding_seq": 1, "alighting_seq": 3}`. `alighting_seq` may be null on a FLAT route.

**200**
```json
{
  "first_name": "Asha",
  "transit_balance": 10000,
  "stages": 2, "fare": 300,
  "pass_valid_to": "2026-12-16" | null,
  "rides_today": 1, "rides_remaining_today": 1 | null, "spend_remaining_today": 700 | null,
  "recent_tap": false
}
```
`fare` is 0 when a valid pass on this route applies. There is no school, class, guardian, Meals or history data. The errors are `STAGE_INVALID`, `NO_ROUTE`, `CARD_UNKNOWN` and `CARD_BLOCKED`. Caps and funds are not refused here: the terminal shows the numbers and the ride call decides.

### POST /terminal/daladala/rides
Headers: `Idempotency-Key: <uuid>`, which becomes `client_ride_id`. A missing key or one that is not a UUID gives 422.
Body: `{"card_uid": "04A23B1C5580", "boarding_seq": 1, "alighting_seq": 3}`

**201** (created) or **200** (replay, `"replayed": true`)
```json
{
  "id": "uuid", "client_ride_id": "uuid", "replayed": false,
  "status": "POSTED",
  "route_code": "R-101", "boarding_stage": "Kimara", "alighting_stage": "Magomeni",
  "stages": 2, "fare": 300, "paid_with": "FARE" | "PASS",
  "pass_valid_to": null,
  "first_name": "Asha",
  "transit_balance_after": 9700,
  "journal_entry_id": "uuid" | null,
  "created_at": "2026-12-10T07:06:12+03:00"
}
```
Errors: `IDEMPOTENCY_CONFLICT` (the same key with another body), `STAGE_INVALID`, `NO_ROUTE`, `CARD_UNKNOWN`, `CARD_BLOCKED`, `RECENT_TAP`, `DAILY_LIMIT_EXCEEDED` and `INSUFFICIENT_FUNDS`.

## Admin (unauthenticated until Phase 7, as before)

### POST /admin/operators · GET /admin/operators
Body: `{"name": "Kimara Posta SACCO", "kind": "SACCO"}` gives **201** `{"id", "name", "kind", "created_at"}`. A duplicate name gives 409 `DUPLICATE`. The GET lists all operators by name.

### GET /admin/operators/{id}
**200** `{...operator, "vehicles": [VehicleOut], "conductors": [ConductorOut], "routes": [RouteSummary], "devices": [DeviceOut]}`. No `secret` key appears anywhere.

### POST /admin/operators/{id}/conductors
`{"name": "Juma", "phone": "0712000111"}` gives **201** ConductorOut `{"id", "operator_id", "name", "phone"}`. The same phone in the operator gives 409.

### POST /admin/operators/{id}/vehicles
`{"plate": "t 123 abc"}` gives **201** VehicleOut `{"id", "operator_id", "plate": "T123ABC", "route_id": null, "conductor_id": null, "active": true}`. A duplicate plate gives 409 and a bad plate 422.

### PATCH /admin/vehicles/{id}
Any of `{"route_id": uuid | null, "conductor_id": uuid | null, "active": bool}` gives **200** VehicleOut. A route or conductor of another operator gives 422 `VALIDATION`. A conductor already on another vehicle gives 409 `DUPLICATE`.

### POST /admin/operators/{id}/routes
```json
{
  "latra_code": "R-101", "origin": "Kimara", "destination": "Posta",
  "stages": ["Kimara", "Ubungo", "Magomeni", "Posta"],
  "fare": {"kind": "STAGE", "bands": [
    {"stages": 1, "adult_fare": 400, "student_fare": 200},
    {"stages": 2, "adult_fare": 600, "student_fare": 300},
    {"stages": 3, "adult_fare": 800, "student_fare": 400}]},
  "pass_price": 5000
}
```
`fare` and `pass_price` are optional. This gives **201** RouteOut (below).
- 422: fewer than 2 stages, more than 40, duplicate names, a band gap, FLAT with more than one band, a fare of 0 or a fraction, or a student fare above the adult fare.
- 409: a duplicate code in the operator.

### GET /admin/routes/{id}
**200** RouteOut `{"id", "operator_id", "latra_code", "origin", "destination", "active", "fare_kind", "pass_price", "stages": [{"seq", "name"}], "bands": [{"stages", "adult_fare", "student_fare"}]}`

### PUT /admin/routes/{id}/stages · PUT /admin/routes/{id}/fare · PUT /admin/routes/{id}/pass-price
- `stages`: `{"stages": ["Kimara", "Ubungo", "Posta"]}`.
- `fare`: `{"kind": "FLAT", "bands": [{"stages": 1, "adult_fare": 500, "student_fare": 200}]}`.
- `pass-price`: `{"pass_price": 5000 | null}`.

Each replaces the whole value and returns **200** RouteOut. Validation is as on create.

### PATCH /admin/routes/{id}
`{"active": bool}` gives **200** RouteOut.

### POST /admin/vehicles/{id}/devices
`{"label": "T123ABC conductor"}` gives **201** `{"device": DeviceOut, "secret": "64 hex"}`. The secret is shown once. DeviceOut gains `kind` and `vehicle_id`.

### GET /admin/devices?kind=DALADALA · POST /admin/devices/{id}/revoke
These are the existing 003 routes. The list gains an optional `kind` filter, and revoke works for both kinds.

### GET /admin/rides
Query: `operator_id`, `date` (Dar), `status` (`POSTED` or `VOIDED`), `limit` (≤ 100, default 50) and `offset`.
**200** `{"items": [RideAdminOut], "total": 12}`, newest first. RideAdminOut is the ride shape above without `replayed` or `transit_balance_after`, plus `student_name`, `vehicle_plate`, `operator_name`, `void_reason` and `voided_at`.

### POST /admin/rides/{id}/void
Headers: `Idempotency-Key`. Body: `{"reason": "Wrong stage"}` (1–300 characters).
**200** RideAdminOut with `status: "VOIDED"`, `void_entry_id` (null for a pass ride), `void_reason` and `voided_at`. The same key returns the same result.
- 409 `ALREADY_VOIDED`: another key on a voided ride.
- 409 `IDEMPOTENCY_CONFLICT`: a key used by another entry.
- 404: unknown ride. 422: empty reason.

## Guardian (Bearer token from Phase 2)

All three routes answer 404 for a student not linked to the guardian.

### GET /me/students/{id}/transit
**200**
```json
{
  "transit_balance": 9700,
  "caps": {"daily_ride_cap": 2 | null, "daily_spend_cap": 1000 | null},
  "today": {"rides": 1, "spent": 300},
  "passes": [{"id": "uuid", "route_code": "R-101", "operator_name": "Kimara Posta SACCO", "valid_from": "2026-12-10", "valid_to": "2026-12-16", "price": 5000, "active": true}],
  "recent_rides": [{"created_at": "...", "route_code": "R-101", "boarding_stage": "Kimara", "alighting_stage": "Magomeni", "fare": 300, "paid_with": "FARE", "status": "POSTED"}],
  "pass_routes": [{"id": "uuid", "latra_code": "R-101", "origin": "Kimara", "destination": "Posta", "operator_name": "Kimara Posta SACCO", "pass_price": 5000}]
}
```
`recent_rides` holds the last 20. `pass_routes` lists the active routes that have a pass price.

### PUT /me/students/{id}/transit-caps
`{"daily_ride_cap": 2 | null, "daily_spend_cap": 1000 | null}` gives **200** `caps`. A value of 0, a negative number, a fraction, or a ride cap above 50 gives 422.

### POST /me/students/{id}/passes
Headers: `Idempotency-Key`. Body: `{"route_id": "uuid"}`.
**201** (or **200** on a replay) `{"id", "route_code", "operator_name", "valid_from", "valid_to", "price", "journal_entry_id", "transit_balance_after"}`.
Errors: `NO_PASS_PRICE`, `PASS_ACTIVE`, `INSUFFICIENT_FUNDS`, `IDEMPOTENCY_CONFLICT`, and 404 for an unknown or inactive route.

## Dev only

### POST /dev/daladala/seed
Available when `APP_ENV=dev` (404 otherwise). It creates:
- operator "Demo SACCO";
- conductor "Juma";
- vehicle `T123ABC`;
- route `R-101` Kimara–Ubungo–Magomeni–Posta, STAGE, with student bands 200/300/400, adult bands 400/600/800, and pass price 5,000.

It assigns the route and the conductor and registers a device.
**201** `{"operator", "vehicle", "route", "device", "secret"}`.
