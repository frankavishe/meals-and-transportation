# Research: Canteen Point of Sale

## R1. Lock order and concurrency

- **Decision**: `charge` locks the student row first (`SELECT … FROM students WHERE id = :id FOR UPDATE`). It then reads today's sales and checks the rules. `post_entry(commit=False)` then locks the touched accounts in id order. Sale and void both lock the sale (void) or the student (sale) before any account lock, so no path takes the student lock after an account lock.
- **Rationale**: The rules (one meal per session, daily limit) depend on rows other than the account balance, so they must be checked under a lock that serialises sales for one student. Locking the MEALS account first and then MERCHANT_PAYABLE inside `post_entry` could deadlock against a void, which locks both accounts in id order.
- **Known limit**: Every sale also locks the single MERCHANT_PAYABLE row, just as every top-up locks TOPUP_CLEARING. This serialises the final posting across canteens. That is fine at pilot scale; per-canteen payable accounts arrive with settlement in Phase 7.
- **Alternatives**:
  - A Postgres advisory lock on the student id: it works, but it is less visible and unusual in this codebase.
  - SERIALIZABLE isolation: this would need retry loops everywhere.

## R2. Device secret

- **Decision**: secret = HMAC-SHA256(`DEVICE_SECRET_MASTER`, `"device:" + device_id`), lowercase hex (64 characters). It is not stored. It is returned once by the register call. Revoking sets the status to REVOKED. A re-registered device gets a new id and so a new secret.
- **Rationale**: HMAC verification needs the raw secret on the server. Deriving it from a master key keeps the database free of usable secrets, so a database dump does not let anyone forge terminals.
- **Config**: `DEVICE_SECRET_MASTER` has a dev placeholder. The app refuses to start with the placeholder when `APP_ENV != dev`, the same guard as `AUTH_SECRET`.
- **Alternatives**:
  - Store a hash: this cannot verify an HMAC.
  - Store the secret encrypted: this needs a key anyway, with more moving parts.
  - Asymmetric (Ed25519) device keys: stronger, but WebCrypto Ed25519 support on older Android WebViews is uneven. This can be revisited in Phase 5.

## R3. Request signing

- **Decision**: The headers are `X-Device-Id`, `X-Timestamp` (Unix seconds), `X-Nonce` (16–64 characters, a random UUID) and `X-Signature` (lowercase hex). The signature is HMAC-SHA256(secret, `METHOD + "\n" + PATH + "\n" + TIMESTAMP + "\n" + NONCE + "\n" + sha256hex(raw_body)`), where PATH is the URL path without the query and an empty body hashes the empty string. The server checks, in this order:
  1. headers present;
  2. device exists and is ACTIVE;
  3. |now − timestamp| ≤ 300 s;
  4. signature, with `hmac.compare_digest`;
  5. nonce unused, by inserting into `device_nonces` (unique (device_id, nonce)).

  Every failure gives 401 `DEVICE_UNAUTHORISED` with a generic message, except a clock problem, which gives 401 `DEVICE_CLOCK_SKEW` so the terminal can tell the cashier to fix the time. The nonce is inserted in its own committed transaction before the handler runs, and nonces older than 10 minutes are deleted then too. `devices.last_seen_at` is updated at the same moment.
- **Rationale**: A simple, documented recipe that the browser can produce with WebCrypto (`crypto.subtle.importKey("raw", …, {name:"HMAC", hash:"SHA-256"})`, `sign`, `digest`). The nonce table stops replay within the skew window, and the timestamp stops it outside.
- **Alternatives**: mTLS, which a browser PWA cannot easily do, and JWT device tokens, which are bearer tokens that can be replayed if leaked.

## R4. Sale idempotency

- **Decision**: The terminal generates `client_sale_id` (UUID v4) when the cashier confirms, and sends it as `Idempotency-Key`. It sends the same id again on retry. The server computes `request_hash` = sha256 of canonical JSON `{card_uid (normalised), items: sorted [(menu_item_id, qty)]}`. The flow:
  1. Look up the sale by (device_id, client_sale_id). If found, the same hash returns it with `replayed: true` (200), and a different hash raises 409 `IDEMPOTENCY_CONFLICT`.
  2. Otherwise run the checks, then call `post_entry` with key `meal:<device_id>:<client_sale_id>` (78 characters, within the limit of 100).
  3. A race on the unique (device_id, client_sale_id) is caught on IntegrityError, and the winner's sale is returned.
- **Rationale**: This follows the top-up pattern from Phase 2. The device id in the key stops two devices from colliding, and it carries over unchanged to the 005 offline sync.

## R5. Time, sessions and "today"

- **Decision**: All day boundaries and session matching use `Africa/Dar_es_Salaam` (the existing `DAR` zone). A session matches when `start_time <= local_time < end_time`, and sessions do not cross midnight (start < end). On create and update, overlapping sessions of the same canteen are refused (422 `SESSION_OVERLAP`). Codes are uppercase `[A-Z_]{2,20}` and unique per canteen. The sale stores `session_code` (null for a snack-only sale outside sessions). The service takes `now` as a parameter so tests can fix the clock.
- **One-meal rule**: Count `sale_items.qty` for `is_meal` items in today's POSTED sales with the same `session_code`. Add the meal quantity in this sale; if the total is above 1, refuse with `MEAL_ALREADY_TAKEN`. A meal item outside every session is refused with `NO_MEAL_SESSION`.
- **Daily limit**: effective = min of the non-null values among `schools.daily_meal_limit` and `students.guardian_daily_meal_limit`, or no limit. Spent today = the sum of `sales.total` for today's POSTED sales. Refuse with `DAILY_LIMIT_EXCEEDED` if spent + total > effective.

## R6. Allergens

- **Decision**: A fixed list `PEANUT, TREE_NUT, MILK, EGG, FISH, SHELLFISH, WHEAT, SOY, SESAME`, kept as a Python constant. `menu_items.allergens` is a `text[]` with CHECK `allergens <@ ARRAY[...]::text[]`. `student_allergens(student_id, allergen)` has a CHECK on the same list. When a cart item shares an allergen with the student, the whole sale is refused with 409 `ITEM_NOT_ALLOWED`. The detail says "An item is not allowed for this student" and the response carries `menu_item_id` so the terminal can highlight it, never the allergen.
- **Rationale**: Tag matching is deterministic and testable, and a fixed list stores the least health data about minors (PDPA 2022). Hiding the allergen from the cashier keeps it out of the terminal's view.
- **Alternatives**:
  - Free-text dietary notes: more data, and not machine-checkable.
  - A warning with a cashier override: the owner chose to block.

## R7. Card reading on the terminal

- **Decision**: Use `new NDEFReader().scan()`. On `reading`, take `event.serialNumber` (format `04:a2:…`), normalise it on the server with the existing `normalise_uid` (`app/schemas/common.py`), and send it to `/terminal/canteen/lookup`. If `"NDEFReader" in window` is false or `isSecureContext` is false, the terminal shows "card reading unavailable" and the simulate-tap field.
- **Facts**: Web NFC runs only in Chrome on Android, needs HTTPS (localhost counts only on the device itself) and a user gesture to start scanning. It reads the UID of NDEF-compatible tags; cards with no NDEF content still give `serialNumber` on `reading` in current Chrome.
- **For the demo on a phone**: `next dev --experimental-https` with the phone on the same LAN, accepting the self-signed certificate, or a tunnel. The API base URL must then also be reachable from the phone, so the API URL is configurable and CORS allows the HTTPS origin.

## R8. Installable terminal (PWA)

- **Decision**: Next's `app/manifest.ts` with `name: "Kadi Moja"`, `start_url: "/terminal/canteen"`, `display: "standalone"`, `orientation: "portrait"`, a theme colour and icons (192 and 512 PNG in `public/`). No service worker in this phase. Chrome's install criteria no longer require one, and offline caching belongs to 005.
- **Device setup**: The admin registers the device and sees the device id and secret once. The cashier pastes them into the terminal's setup screen (a QR code is a later enhancement). They are kept in `localStorage` under `kadi.terminal`. A "forget device" button clears them.

## R9. Privacy of the lookup

- **Decision**: `POST /terminal/canteen/lookup` returns:
  - `first_name`: the first whitespace token of `full_name`;
  - `class_name`;
  - `meals_balance`;
  - `daily_limit` (effective, or null);
  - `spent_today`;
  - `remaining_today` (null when there is no limit);
  - `meal_taken_this_session` (bool);
  - the current `session_code`.

  It returns no allergens, guardian data, card history or Transit balance. An unknown, blocked or wrong-school card gets the same error codes as a sale.
- **Rationale**: The cashier needs to confirm the right child and see why a sale might fail, and nothing more.
