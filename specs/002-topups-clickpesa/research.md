# Research: Mobile-Money Top-ups and Guardian Portal

Sources: the ClickPesa developer docs at docs.clickpesa.com, read 2026-12-08:
- the Quickstart
- the USSD push OpenAPI
- the payment status query OpenAPI
- the Checksum, Webhooks, Payment status and Sandbox pages

## R1. ClickPesa collection flow

- **Decision**: Use USSD push. The flow is: `POST /third-parties/generate-token`, then `POST /third-parties/payments/initiate-ussd-push-request`, then a webhook, with a fallback of `GET /third-parties/payments/{orderReference}`. The base URL is `https://api.clickpesa.com` and is configurable.
- **Details used**:
  - Token: send `client-id` and `api-key` as headers. The response is `{"success":true,"token":"Bearer …"}`, and the token is sent unchanged as `Authorization`. It is valid for 1 h, and a new one can be minted at most once every 3 min per client and IP. We cache it for 55 min and refresh it once on a 401.
  - Initiate: the body is `{amount: "<string>", currency: "TZS", orderReference, phoneNumber: "255XXXXXXXXX", checksum?}`. The response includes `status` (PROCESSING, SUCCESS, FAILED or SETTLED) and `id`. A reused reference returns 409.
  - Query: the response is an **array** of payments with `status`, `collectedAmount`, `message` and `id`. The statuses are SUCCESS, SETTLED, PROCESSING, PENDING, FAILED, ON-HOLD, REFUNDED and REVERSED. An unknown reference returns 404.
- **Status mapping**:
  - SUCCESS and SETTLED mean succeeded.
  - FAILED means failed.
  - PROCESSING and PENDING mean still pending.
  - ON-HOLD, REFUNDED and REVERSED are logged and left unchanged. They are handled in Phase 7 reconciliation.
- **Preview endpoint**: The preview USSD push call (which checks the available method and fee) is skipped. Fees are out of scope, and a failed initiate already gives the user a clear error.
- **Alternatives**: hosted checkout links. These were rejected because a USSD prompt on the payer's own phone is the expected local experience.

## R2. Webhook authenticity

- **Decision**: Verify the `checksum` field in the webhook JSON body:
  1. Remove `checksum` and `checksumMethod`.
  2. Sort keys recursively.
  3. Serialise compact (`separators=(",", ":")`, `ensure_ascii=False`, which matches JS `JSON.stringify`).
  4. Compute HMAC-SHA256 with `CLICKPESA_CHECKSUM_KEY` and compare the lowercase hex with `hmac.compare_digest`.
  A missing or wrong checksum returns 401 and changes nothing.
- **Configuration**: Checksum is optional per ClickPesa account. Principle V requires verified webhooks, so ClickPesa mode needs `CLICKPESA_CHECKSUM_KEY`. Without it, the provider refuses to verify and every webhook is rejected. The same algorithm signs our outgoing initiate requests.
- **Defence in depth**:
  - A success is credited only if the confirmed amount equals the top-up amount. A mismatch marks the top-up FAILED with reason `AMOUNT_MISMATCH` for manual review.
  - Unknown order references are acknowledged with 200 and ignored.
- **Open risk**: The docs give no expected-output test vector. Our tests pin our own vectors. The first live payment must confirm that byte-level serialisation matches ClickPesa's, which is a quickstart step. Number formatting matters most, because amounts arrive as strings in webhook samples.
- **Alternatives**:
  - Header signatures: ClickPesa documents none.
  - An IP allowlist: considered as an extra layer in deployment, but not a substitute.

## R3. Mock provider

- **Decision**: `MockProvider` is used whenever `CLICKPESA_CLIENT_ID` or `CLICKPESA_API_KEY` is empty.
  - It speaks the ClickPesa wire format and checksum algorithm, signing with a fixed dev key.
  - `initiate` returns PROCESSING, unless the payer number ends in `0000`, which simulates an immediate failure.
  - `query_status` returns PROCESSING.
  - `POST /dev/topups/{id}/simulate` builds a signed `PAYMENT RECEIVED` or `PAYMENT FAILED` payload and feeds it to the same `handle_webhook` code the HTTP route uses.
- **Rationale**: The real verification path runs locally, and no tunnel is needed.

## R4. Exactly-once crediting

- **Decision**: `apply_provider_result` does the following in one transaction:
  1. `SELECT … FOR UPDATE` on the top-up row.
  2. If the top-up is already SUCCEEDED, do nothing.
  3. On success, call `post_entry(commit=False, key=f"topup:{order_ref}", entry_type=TOPUP, …)`, set status SUCCEEDED and `journal_entry_id`, then commit.
- **Database guards**:
  - `journal_entries.idempotency_key` is unique and `topups.journal_entry_id` is unique, so even a bug cannot post twice.
  - A CHECK enforces that the status is SUCCEEDED exactly when `journal_entry_id` is set.
- **Late success**: A success arriving for an EXPIRED or provider-FAILED top-up is still credited, because money was taken (spec edge case). An `AMOUNT_MISMATCH` failure is never auto-credited.
- **Late failure**: A failure arriving after SUCCEEDED is logged and ignored.
- **Change to Phase 1 code**: `post_entry` gains `commit: bool = True`. With `False` it flushes but does not commit, and its rollback-on-error behaviour is unchanged.
- **Alternatives**: posting the entry and then updating the top-up in a second transaction. It is correct thanks to the ledger key, but it leaves a window where the top-up shows PENDING while the ledger is credited. Rejected.

## R5. Starting a top-up

- **Decision**:
  1. Validate the request, and enforce idempotency with the `Idempotency-Key` plus a SHA-256 request hash stored on the top-up.
  2. Insert a PENDING row with `order_reference = "KM" + 18 uppercase hex characters` (20 characters, alphanumeric) and **commit**.
  3. Call the provider outside the transaction.
  4. If the provider errors (network, 4xx or 5xx), mark the row FAILED with the provider's message. If it returns FAILED, mark it FAILED.
  5. The response gives the current top-up.
- **Rationale**: Committing first means a webhook can never refer to an order we have no record of, and a crash after the provider call leaves a PENDING row that a refresh can settle.

## R6. Expiry

- **Decision**: No background worker in this phase. `refresh_topup`, which the guardian triggers or the portal polls, works like this:
  1. Query the provider and apply the result.
  2. If the top-up is still pending and older than `TOPUP_PENDING_TIMEOUT_MIN` (30), mark it EXPIRED.
- **Alternatives**: a scheduled sweeper. Deferred to Phase 7 reconciliation.

## R7. Guardian authentication

- **Decision**:
  - A phone OTP with a 6-digit code from `secrets.randbelow`.
  - The code is stored as `HMAC-SHA256(AUTH_SECRET, phone:code)`. It expires after 5 minutes, allows 5 attempts and can be used once.
  - Rate limit: at most 3 code requests per phone in 10 minutes, counted from `guardian_otps` rows.
  - For an unknown phone, the system responds with the same 202 and creates no row.
  - In dev (`APP_ENV=dev`) the response includes `dev_code`, and the code is also logged.
  - The session is a PyJWT HS256 token with claims `sub=guardian_id`, `iat` and `exp` (12 h), sent as `Authorization: Bearer …`. The frontend stores it in `localStorage`. This keeps things simple for the PWA, and the trade-off is noted for the Phase 7 security review.
- **Alternatives**:
  - Server-side session table: more moving parts for no gain yet.
  - httpOnly cookie: the API runs on a different origin (port 8010), so cross-site cookies complicate local development.

## R8. Phone formats

- **Decision**: Reuse `normalise_phone` from `app/schemas/common.py`, which stores numbers as `+255XXXXXXXXX`. Send `255XXXXXXXXX` to ClickPesa by stripping the `+`.
