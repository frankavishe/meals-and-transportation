# Quickstart: Offline Terminals and Sync

The milestone demo: both terminals take taps with the network off and post them all exactly once when it comes back.

## Prerequisites

- Postgres on 5433 (`docker compose up -d db`). Migrate with `cd backend && uv run alembic upgrade head` (to `0005`).
- API on 8010, with CORS for the frontend port:
  `cd backend && CORS_ORIGINS=http://localhost:3010 uv run uvicorn app.main:app --port 8010`
- Frontend on 3010: `cd frontend && npm run dev -- -p 3010`
- Seed a school, a student with an active card, a canteen terminal (`POST /dev/canteen/seed`) and a daladala terminal (`POST /dev/daladala/seed`), as in the 003 and 004 quickstarts. Credit Meals 3,000 and Transit 1,000.

## Automated checks

```bash
cd backend && uv run pytest            # all phases, including test_offline_*.py and test_sync_*.py
cd frontend && npm test                # offline decision rules (node --test)
cd frontend && npx next typegen && npx tsc --noEmit && npm run lint
git grep --untracked -n -i -E "\bdart\b|\bbrt\b"   # only the prohibition lines
```

## Demo 1: canteen offline and back

1. Open `http://localhost:3010/terminal/canteen` with the seeded device. The header shows "Online · refreshed just now · 0 waiting".
2. In DevTools → Network, choose **Offline**. The header turns to "Offline".
3. Charge a 1,500 lunch for the student: you see "Paid (offline)" and "Meals ≈ 1,500", with 1 waiting. Charge a 500 juice: 2 waiting.
4. Reload the page while still offline. The queue still shows 2 waiting.
5. Try a third sale of 4,000. With the default Meals offline limit of 2,000: 3,000 − 2,000 − 4,000 = −3,000 < −2,000, so it is refused as "offline limit reached".
6. Switch the network back **Online**. Within seconds you see 0 waiting, with "Last sync: 2 posted". The admin student page shows Meals 1,000 and two meal purchases. `/admin/sales` shows both with an "offline" badge.

## Demo 2: daladala offline, exceptions and negative balance

1. Open `/terminal/daladala`, go offline, and charge a 2-stage ride (300) and then, on another stage pair 2+ minutes later or after changing the device clock, more rides until Transit falls to about −700 (limit 1,000). Each ride shows "Paid (offline)".
2. While the conductor terminal is offline, block the card in the admin student page.
3. Tap the card again offline. It is still accepted, because the terminal has not refreshed.
4. Go online. All rides post. The last one appears in `/admin/terminals` → Exceptions as `CARD_BLOCKED`. The student's Transit is negative and is shown as "owed" on the admin and guardian pages. It also appears under "Negative balances".
5. Try an online ride with a new card for the same student: it is refused for insufficient funds. Top up 2,000 to Transit: the balance is 2,000 minus the debt.
6. Mark the exception reviewed with a note. It moves to Reviewed.

## Demo 3: exactly once

```bash
cd backend && uv run pytest tests/test_sync_idempotency.py -q
```
Covered here: the same batch sent twice; a batch sent concurrently from two threads; a tap first sent online with its answer lost and then synced; a repeated rejected tap.

## Demo 4: gaps and stale data

- In DevTools → Application → IndexedDB, delete one QUEUED journal row before going online. After the sync, `/admin/terminals` shows a gap at that sequence number.
- Set the device clock 25 hours ahead (or edit the stored snapshot's `fetched_at_local`). Every tap is refused with "Connect to refresh".
