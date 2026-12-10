# Quickstart: Canteen Point of Sale

## Prerequisites

The Phase 1 and 2 setup from the README (Postgres on 5433, `uv sync`, `npm install`). Leave the `CLICKPESA_*` values empty so the mock provider is used.

```powershell
cd backend
uv run alembic upgrade head    # applies 0003_canteen
uv run uvicorn app.main:app --reload --port 8010
```

`DEVICE_SECRET_MASTER` may stay empty in dev (a placeholder is used). Outside dev the API refuses to start without it.

## Automated checks

```powershell
cd backend;  uv run pytest; uv run ruff check .
cd frontend; npx next typegen; npx tsc --noEmit; npm run lint
git grep --untracked -n -i -E "\bdart\b|\bbrt\b"     # expect no matches (Principle I)
```

## Demo on a desktop (simulate tap)

1. Go to `/admin/students` and create a school, a guardian `0712345678` and a student linked to them, then issue card `04A23B1C5580`.
2. Go to `/admin/canteens`, create a canteen for the school, and add sessions BREAKFAST and LUNCH so that **now** falls inside one of them. Add items: "Wali maharage" 1,500 (meal), "Chapati" 500 (meal), "Karanga" 300 (snack, PEANUT) and "Juisi" 400 (snack). Register a device "Counter 1" and copy the **device id and secret** (shown once).
   - Shortcut: `POST /dev/canteen/seed` with the school id.
3. Go to `/guardian/login`, sign in with `0712345678`, top up **5,000** to Meals, and click **Simulate success**. Meals is 5,000.
4. On the guardian student page, tick **PEANUT** and set a daily limit of **2,000**. The page shows the school default (none) and the effective limit of 2,000.
5. Open `/terminal/canteen`, paste the device id and secret, and save. The menu and the current session appear.
6. Add "Wali maharage" and type `04:a2:3b:1c:55:80` in **Simulate tap**. The preview shows "Asha · Std 5 · Meals 5,000 · Remaining today 2,000". Confirm: **Paid**, new balance 3,500.
7. Add "Chapati" and tap again: refused, **meal already taken** for this session.
8. Add "Karanga" and tap: refused, **item not allowed for this student**. The screen does not mention peanuts.
9. Add "Juisi" ×2 (800) and tap: refused, **daily limit reached** (remaining 500). Change it to ×1 (400): paid, balance 3,100.
10. On the guardian student statement, two `MEAL_PURCHASE` lines appear (−1,500 and −400).
11. Go to `/admin/sales`: both sales are listed. Void the 1,500 sale with reason "Wrong student". Meals is back to 4,600, the statement shows a REVERSAL of +1,500, and the sale shows **Voided**. Voiding it again is refused.
12. Go to `/admin/canteens`, revoke "Counter 1", and try any action on the terminal: it shows **device not authorised**.
13. `GET /ledger/trial-balance`: `accounts_total` is 0.

Replay check: on the terminal, turn the network off just after confirming, then retry. Only one sale is recorded (the retry reuses the same sale reference).

## Demo on Android (real card tap)

Web NFC needs Chrome on Android and HTTPS.

1. On the PC, find its LAN IP, for example `192.168.1.20`.
2. Start the frontend with HTTPS: `cd frontend; npx next dev --experimental-https -H 0.0.0.0`.
3. Start the API on the LAN: `uv run uvicorn app.main:app --host 0.0.0.0 --port 8010`.
4. In `backend/.env`, add `https://192.168.1.20:3000` to `CORS_ORIGINS`. In `frontend/.env.local`, set `NEXT_PUBLIC_API_URL=http://192.168.1.20:8010`. If the browser blocks mixed content, put the API behind the same HTTPS tunnel or proxy instead.
5. On the phone, open `https://192.168.1.20:3000/terminal/canteen` in Chrome and accept the certificate warning. Choose **Install app** from the menu.
6. Set up the device as in step 5 above, add an item, press **Tap card** and hold the student's card to the back of the phone. The flow continues as in step 6.

If no Android device with NFC is available, record that this step was not run. The desktop simulate-tap flow uses the same API.
