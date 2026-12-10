# Quickstart: Daladala Fares

## Prerequisites

You need the Phase 1–3 setup from the README: Postgres on 5433, `uv sync` and `npm install`. Port 3000 is often taken on this machine, so run the frontend on 3010 and allow it in CORS.

```powershell
cd backend
uv run alembic upgrade head    # applies 0004_daladala
$env:CORS_ORIGINS = '["http://localhost:3010"]'
uv run uvicorn app.main:app --reload --port 8010
cd ../frontend; npx next dev -p 3010
```

## Automated checks

```powershell
cd backend;  uv run pytest; uv run ruff check .
uv run pytest tests/test_fare_engine.py -v     # milestone: every stage pair on every test route
cd frontend; npx next typegen; npx tsc --noEmit; npm run lint
git grep --untracked -n -i -E "\bdart\b|\bbrt\b"
```

The grep may match only the existing prohibition lines: the constitution, the 001 and 004 specs' "must not" requirements, and earlier task notes. It must not match anything under `backend/`, `frontend/`, or the 004 plan, data model, contracts or quickstart.

## Demo on a desktop (simulate tap)

1. Go to `/admin/students` and create a school, a guardian `0712345678` and a student "Asha" linked to them. Issue card `04A23B1C5580`.
2. Go to `/admin/daladala` and create the operator "Demo SACCO" (SACCO), conductor "Juma", and vehicle `T123ABC`.
3. Create route `R-101` with stages Kimara, Ubungo, Magomeni and Posta. Give it a STAGE fare with student bands 200 / 300 / 400 and adult bands 400 / 600 / 800, and a pass price of 5,000.
4. Assign the route and conductor to the vehicle. Register a device and copy the **device id and secret**, which are shown once.
   - Shortcut for steps 2–4: `POST /dev/daladala/seed`.
5. Sign in at `/guardian/login` as `0712345678`. Top up **10,000** to Transit, click **Simulate success**, and check that Meals is unchanged.
6. Open `/terminal/daladala`, paste the device id and secret, and save. The header shows `T123ABC · R-101 Kimara → Posta · Juma`.
7. Choose boarding **Kimara** and destination **Magomeni**. The fare shown is **300**. Type `04:a2:3b:1c:55:80` in **Simulate tap**. The preview shows "Asha · Transit 10,000 · Fare 300". Confirm: the terminal shows **Paid**, with a new balance of 9,700.
8. Tap the same card again at once. It is refused as **already paid** (recent tap).
9. As the guardian, set the daily ride cap to **1**. Wait 2 minutes (the recent-tap window) and tap Ubungo → Posta. It is refused as **daily limit reached (rides)**. Clear the cap.
10. As the guardian, buy a **weekly pass** for R-101. Transit falls by 5,000 to 4,700, and the pass shows a valid-to date 6 days from today. Tap Kimara → Posta: the terminal shows **Pass**, the fare is 0 and Transit stays at 4,700.
11. On the guardian student page: Transport lists the pass and the rides. The statement shows `FARE_PAYMENT` −300 and `PASS_PURCHASE` −5,000, and no Meals lines.
12. Go to `/admin/rides` and void the 300 ride with the reason "Wrong stage". Transit goes back to 5,000, the statement shows a REVERSAL of +300, and the ride is marked **Voided**. Voiding it again is refused.
13. Revoke the device in `/admin/daladala`. Any action on the terminal now shows **device not authorised**. A canteen device's credentials pasted into the daladala terminal are refused in the same way.
14. `GET /ledger/trial-balance` gives `accounts_total` = 0.

Replay check: turn the network off just after confirming, then retry. Only one ride is recorded, because the retry reuses the same ride reference.

## Demo on Android (real card tap)

Follow "Demo on Android" in `specs/003-canteen-pos/quickstart.md`, opening `/terminal/daladala` in place of the canteen page. If no Android device with NFC is available, record that this step was not run.

## Measured (2026-12-10, desktop, local API and web app)

- Steps 1–14 were run against the live API on 8010 with a script (simulated taps, signed like the terminal). All passed. Step 9 used a second vehicle instead of waiting out the 2-minute recent-tap window. The trial balance stayed at 0.
- Conductor terminal in Chrome at `/terminal/daladala` (port 3010): the header showed `T123ABC · R-101`, `Kimara → Posta · Conductor: Juma`. A ride from Kimara to Magomeni, tapped by UID `04:..` with separators, showed **Paid** TSh 300, and Transit went from 5,000 to 4,700.
- **SC-001, tap to paid**: 58 ms on screen; 53 ms for `POST /terminal/daladala/rides` in the network timing. API-only sample of 10 rides: median 33 ms, max 36 ms. Target < 3 s.
- **SC-002, stage pick to paid screen**: 9.6 s, driven by browser automation. Almost all of this is the automation's latency between actions (about 1–2 s per step across six steps), not the app's. A person picking the stages should be well under 10 s, but this was not timed with a person.
- **Canteen regression**: a canteen device stored under the old `kadi.terminal` key opened through the `/terminal` launcher with its device after migration, and sold a juice (TSh 500, Meals 5,000 → 4,500). "Switch terminal" then opened the daladala terminal.
- **Android tap**: not run (no NFC Android device available in this session).
