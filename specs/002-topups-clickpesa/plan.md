# Implementation Plan: Mobile-Money Top-ups and Guardian Portal

**Branch**: `002-topups-clickpesa` | **Date**: 2026-12-08 | **Spec**: [spec.md](spec.md)
**Input**: Feature specification from `specs/002-topups-clickpesa/spec.md`

## Summary

Guardians sign in with a phone OTP and can then top up their linked students' MEALS or TRANSIT pockets by mobile money. Payments go through a `PaymentProvider` adapter: ClickPesa USSD push in real use, and an in-process mock in development. A top-up row tracks the payment from PENDING to SUCCEEDED, FAILED or EXPIRED.

A checksum-verified provider webhook, or a status poll, settles the top-up. On success, one `TOPUP` ledger entry credits the pocket (TOPUP_CLEARING → pocket), posted in the same transaction as the status change and under a row lock on the top-up. The ledger idempotency key `topup:<order_ref>` makes a second credit impossible even across crashes.

The guardian portal also gives guardians their students' statements and the guardian-authorised pocket transfer. Admins get a read-only list of top-ups.

## Technical Context

**Language/Version**: Python 3.13 (backend), TypeScript / Next.js 16 App Router (frontend)
**Primary Dependencies**: FastAPI, SQLAlchemy 2.x, Alembic, Pydantic v2, psycopg 3, httpx (already installed with `fastapi[standard]`), and **PyJWT** (new) for guardian session tokens.
**Storage**: PostgreSQL 17, with new tables `topups` and `guardian_otps` and the TOPUP entry type.
**Testing**: pytest against real Postgres (`kadi_test`). The ClickPesa client is tested with `httpx.MockTransport`, so tests make no network calls.
**Target Platform**: Local development on Windows. Webhooks need a public URL in real use (a tunnel). The mock provider avoids that locally.
**Project Type**: Web application (backend API + frontend)
**Performance Goals**: The balance is visible within 5 s of confirmation (SC-002). The portal polls every 3 s.
**Constraints**:
- Integer TZS only, between 1,000 and 500,000 per top-up.
- ClickPesa order reference: alphanumeric, at most 20 characters.
- ClickPesa has no sandbox, so real tests use small live amounts.
- A token lasts 1 hour, and a new one can be minted at most once every 3 minutes.
**Scale/Scope**: Pilot schools with a few hundred guardians.

## Constitution Check

| Principle | Status | How |
| --- | --- | --- |
| I. Daladala-only | PASS | No transit changes; the grep check stays in the quickstart |
| II. Ledger integrity | PASS | TOPUP is a normal balanced entry through `post_entry`. Ledger key `topup:<order_ref>`, a unique `topups.journal_entry_id` and a `FOR UPDATE` lock on the top-up give exactly one credit. Starting a top-up needs an Idempotency-Key, checked with a request hash. Amounts are BIGINT. |
| III. Pocket separation | PASS | A top-up credits only the chosen pocket. Guardian transfers reuse `transfer_between_pockets`, with the guardian taken from the session instead of the request body. |
| IV. Offline-first | N/A | No terminals in this phase |
| V. Security & privacy | PASS | Webhooks are checksum-verified (HMAC-SHA256) before any change, and ClickPesa mode refuses to run without a checksum key. OTP codes are stored as HMAC hashes. Sessions are signed JWTs with a 12 h expiry. Guardian endpoints are scoped to linked students and answer 404 otherwise. Secrets live in `.env`. The OTP request does not reveal whether a number is registered. |
| VI. Test-first | PASS | Tests for the adapter, top-up state machine, webhook idempotency and concurrency, and auth come before the code that makes them pass |
| VII. Small phases | PASS | One provider behind an adapter with a mock. SMS stays mocked until Phase 6. |

Post-design re-check: PASS. There is one deliberate change to the Phase 1 ledger API: `post_entry` gets a `commit: bool = True` keyword so a caller can post an entry atomically with its own row update. The default keeps existing behaviour.

## Project Structure

### Documentation (this feature)

```text
specs/002-topups-clickpesa/
├── plan.md  research.md  data-model.md  quickstart.md
├── contracts/api.md
└── checklists/requirements.md
```

### Source Code

```text
backend/
├── app/
│   ├── config.py                 # + auth_secret, topup_min/max, pending timeout, otp limits, clickpesa_*
│   ├── ledger/service.py         # post_entry(commit=...) ; TOPUP entry type
│   ├── models/ledger.py          # + TOPUP in ENTRY_TYPES
│   ├── models/topup.py           # TopUp, GuardianOtp
│   ├── payments/
│   │   ├── __init__.py           # get_provider()
│   │   ├── base.py               # PaymentProvider protocol, ProviderResult, WebhookEvent, ProviderError
│   │   ├── checksum.py           # canonical JSON + HMAC-SHA256 (ClickPesa algorithm)
│   │   ├── clickpesa.py          # httpx client: token cache, initiate, query
│   │   └── mock.py               # in-process provider, same wire format, dev checksum key
│   ├── services/topups.py        # start_topup, apply_provider_result, handle_webhook, refresh_topup
│   ├── services/auth.py          # request_otp, verify_otp, issue/decode token
│   ├── schemas/topups.py  schemas/auth.py
│   └── api/
│       ├── deps.py               # + CurrentGuardian
│       ├── auth.py               # /auth/otp/request, /auth/otp/verify
│       ├── guardian.py           # /me/...
│       ├── webhooks.py           # /webhooks/clickpesa
│       ├── topups_admin.py       # /admin/topups
│       └── dev.py                # + /dev/topups/{id}/simulate
├── migrations/versions/0002_topups.py
└── tests/
    ├── test_checksum.py  test_clickpesa_client.py
    ├── test_auth.py  test_topups.py  test_webhooks.py  test_topup_concurrency.py
    └── test_guardian_portal.py

frontend/src/
├── lib/api.ts (auth header)  lib/session.ts  lib/i18n.ts (+labels)
└── app/
    ├── guardian/login/page.tsx
    ├── guardian/page.tsx                       # my students
    ├── guardian/students/[id]/page.tsx + view  # top-up, status poll, statement, transfer
    └── admin/topups/page.tsx
```

**Structure Decision**: Extend the existing `backend/` + `frontend/` layout. Payments get their own package so later providers (and payouts in Phase 7) slot in beside ClickPesa.

## Complexity Tracking

No constitution violations to justify.
