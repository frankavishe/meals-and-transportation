# Quickstart: Top-ups and Guardian Portal

## Prerequisites

Phase 1 setup from the README (Postgres on 5433, `uv sync`, `npm install`).

```powershell
cd backend
uv sync                        # pulls pyjwt
uv run alembic upgrade head    # applies 0002_topups
uv run uvicorn app.main:app --reload --port 8010
```

Leave the `CLICKPESA_*` values empty in `backend/.env`, so the **mock provider** is used.

## Automated checks

```powershell
cd backend;  uv run pytest; uv run ruff check .
cd frontend; npx next typegen; npx tsc --noEmit; npm run lint
```

## Demo (mock provider)

1. Go to `/admin/students` and create a school, a guardian with phone `0712345678`, and a student linked to that guardian.
2. Go to `/guardian/login`, enter `0712345678`, then enter the 6-digit code. In dev the code is shown on screen. The student appears with Meals 0 and Transit 0.
3. Open the student and top up **5,000** to **Meals** from `0712345678`. The status shows "Pending: check your phone".
4. Click **Simulate success**. Within a few seconds the status becomes "Succeeded", Meals is 5,000, and the Meals statement shows a TOPUP line of +5,000.
5. Click **Simulate success** again. Nothing changes: still one TOPUP line and Meals 5,000.
6. Start another top-up of 2,000 to Transit and click **Simulate failure**. The status becomes "Failed: Insufficient balance" and Transit stays 0.
7. Try 500 TZS. It is rejected with the 1,000 to 500,000 limit message.
8. Move 1,000 from Meals to Transit. The result is Meals 4,000 and Transit 1,000.
9. Go to `/admin/topups`. Both top-ups are listed, and the Failed filter shows only the second.
10. Sign in as a different guardian. The first guardian's student is not listed, and opening its URL shows "not found".

Webhook signature check with a bad checksum (expect 401):

```powershell
curl.exe -s -o NUL -w "%{http_code}" -X POST http://localhost:8010/webhooks/clickpesa `
  -H "Content-Type: application/json" `
  -d '{\"event\":\"PAYMENT RECEIVED\",\"data\":{\"orderReference\":\"X\"},\"checksum\":\"bad\"}'
```

## Live ClickPesa (optional, real money)

ClickPesa has **no sandbox**, so use a small amount such as 1,000 TZS.

1. Set `CLICKPESA_CLIENT_ID`, `CLICKPESA_API_KEY` and `CLICKPESA_CHECKSUM_KEY` in `backend/.env`. Checksum must be enabled in the ClickPesa app.
2. Expose port 8010 through a tunnel, and set the application's webhook URL to `https://<tunnel>/webhooks/clickpesa`.
3. Top up 1,000 TZS from your own phone and approve the USSD prompt.
4. The top-up should become Succeeded through the webhook. This confirms that our checksum matches ClickPesa's byte for byte (research R2).
5. If the webhook is rejected with 401 `BAD_SIGNATURE`, use **Check status** (refresh) to settle the top-up through the status query, then compare the serialisation.

## Constitution check

```powershell
git grep -n -i -E "\bdart\b|\bbrt\b" -- specs backend frontend/src   # expect no output
```
