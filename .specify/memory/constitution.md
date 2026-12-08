<!--
Sync Impact Report
- Version change: template → 1.0.0 (initial ratification)
- Added principles: I–VII (all new)
- Added sections: Technology & Compliance Constraints, Development Workflow
- Templates requiring updates: none (plan/spec/tasks templates read this file at runtime) ✅
- Deferred TODOs: none
-->

# Kadi Moja (Student Meals & Daladala Pay) Constitution

One NFC card or wristband per student, paying for school canteen meals and daladala
fares in Dar es Salaam, funded by parents and sponsors through mobile money.

## Core Principles

### I. Daladala-Only Transit (NON-NEGOTIABLE)
Transit features MUST target daladala (minibus) operators, vehicles, routes and conductors
only. DART/BRT integration, fare tables, branding or data models MUST NOT appear in specs,
code, seed data or UI. Fare rules follow LATRA-regulated daladala fares, including the
student concession fare.

### II. Ledger Integrity (NON-NEGOTIABLE)
- Money is stored and computed as integer Tanzanian shillings (TZS). Floats are forbidden
  for amounts.
- Every money movement is a double-entry journal entry whose postings sum to zero,
  enforced both in the service layer and by the database.
- The ledger is append-only. Mistakes are corrected by reversal entries, never by
  UPDATE or DELETE of postings.
- Student pocket balances MUST NOT go negative through online transactions.
- Every write that moves money MUST be idempotent via a client-supplied idempotency key.

### III. Pocket Separation
A student has separate MEALS and TRANSIT pockets. Funds in one pocket MUST NOT pay for
the other pocket's purpose. Sponsor-restricted funds stay restricted. Moving money between
pockets is an explicit, guardian-authorised, ledgered transfer.

### IV. Offline-First Terminals
Canteen and daladala terminals MUST keep working without connectivity: taps are queued
locally with a client-generated UUID and a per-device sequence number, then synced. Sync
MUST be idempotent (exactly-once posting). Offline risk is bounded by server-issued
per-card offline limits and a blocklist.

### V. Security & Child Privacy
- Terminal requests are authenticated with per-device credentials and signed.
- Payment-provider webhooks MUST have their signatures verified before any ledger change.
- Secrets live only in environment files that are git-ignored; never in source.
- Collect minimal personal data about minors, consistent with Tanzania's Personal Data
  Protection Act 2022. Guardians see only their own students.

### VI. Test-First for Money and Fares
Ledger, top-up, fare-engine and sync logic MUST have failing tests written before the
implementation. Each phase ends with a green test suite and a runnable demo.

### VII. Small Phases, Simple Choices
Work ships in small spec-kit features (specify → plan → tasks → implement), each ending at
a demonstrable milestone. Prefer boring, well-known tools; external providers (mobile money,
SMS, USSD) sit behind adapters with a mock implementation for local development.

## Technology & Compliance Constraints
- Backend: Python, FastAPI, SQLAlchemy 2.x, Alembic, Pydantic v2, pytest; managed with uv.
- Frontend: Next.js (App Router, TypeScript, Tailwind); terminals are an installable PWA
  using Web NFC on Android POS devices (e.g. Sunmi, Telpo).
- Database: PostgreSQL (Docker for local development).
- Mobile money: ClickPesa first (M-Pesa, Mixx by Yas/Tigo Pesa, Airtel Money, HaloPesa),
  behind a `PaymentProvider` adapter.
- Currency: TZS only. Time zone: Africa/Dar_es_Salaam. UI languages: Swahili and English.

## Development Workflow
- Each phase is one spec-kit feature in `specs/NNN-name/` on its own branch.
- The AI assistant may create branches and files but MUST NOT stage, commit or push; the
  project owner performs all commits and pushes after reviewing each milestone.
- A milestone is done only when backend tests, frontend lint/tests pass and the
  milestone's demo flow works locally.

## Governance
This constitution overrides other practices. Amendments require the owner's approval, a
version bump (MAJOR: principle removed or redefined; MINOR: principle or section added;
PATCH: wording) and an updated Sync Impact Report. Every plan's Constitution Check MUST
verify principles I–VII.

**Version**: 1.0.0 | **Ratified**: 2026-12-08 | **Last Amended**: 2026-12-08
