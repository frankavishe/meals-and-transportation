/**
 * The terminal's offline rules (spec 005 US2). Run with `npm test` (node --test).
 */

import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  canteenLookup,
  darDay,
  darTime,
  decideRide,
  decideSale,
  isStale,
  normaliseUid,
  rideLookup,
} from "./decide.ts";
import type { CanteenSnapshot, DaladalaSnapshot, JournalTap, Stored } from "./types.ts";

// 2026-12-11 12:00 in Dar es Salaam (UTC+3) = 09:00 UTC.
const NOON = Date.UTC(2026, 11, 11, 9, 0, 0);
const MIN = 60_000;
const HOUR = 60 * MIN;
const UID = "04A2000000AA";

function canteenSnap(card: Partial<Record<string, unknown>> = {}, fetched = NOON - 10 * MIN): Stored<CanteenSnapshot> {
  return {
    fetched_at_local: fetched,
    data: {
      issued_at: "2026-12-11T11:50:00+03:00",
      day: "2026-12-11",
      last_seq: 0,
      offline_window_hours: 24,
      menu: {
        canteen: { id: "c1", name: "Main" },
        device: { id: "d1", label: "Counter" },
        current_session: null,
        sessions: [
          { code: "BREAKFAST", start_time: "06:00:00", end_time: "09:00:00" },
          { code: "LUNCH", start_time: "11:00:00", end_time: "15:00:00" },
        ],
        items: [
          { id: "lunch", name: "Wali", price: 1500, is_meal: true },
          { id: "juice", name: "Juice", price: 500, is_meal: false },
          { id: "peanut", name: "Peanut bar", price: 300, is_meal: false },
        ],
        server_time: "2026-12-11T11:50:00+03:00",
      },
      cards: [
        {
          uid: UID,
          status: "ACTIVE",
          first_name: "Asha",
          class_name: "Std 5",
          balance: 500,
          offline_limit: 1000,
          daily_limit: null,
          spent_today: 0,
          sessions_used: [],
          disallowed_item_ids: ["peanut"],
          ...card,
        } as CanteenSnapshot["cards"][number],
        { uid: "04FF00000001", status: "BLOCKED" },
      ],
    },
  };
}

function tap(over: Partial<JournalTap>): JournalTap {
  return {
    client_id: Math.random().toString(36),
    kind: "canteen",
    seq: 1,
    state: "QUEUED",
    tapped_ms: NOON - 5 * MIN,
    snapshot_issued_at: null,
    card_uid: UID,
    amount: 0,
    meal_qty: 0,
    session_code: null,
    route_id: null,
    body: null,
    result: null,
    done_at_local: null,
    ...over,
  };
}

const juice = (qty = 1) => [{ id: "juice", qty }];

describe("helpers", () => {
  it("normalises UIDs like the server", () => {
    assert.equal(normaliseUid("04:a2:00:00:00:aa"), UID);
    assert.equal(normaliseUid(" 04-A2 0000 00AA "), UID);
    assert.equal(normaliseUid("xyz"), null);
  });

  it("uses Africa/Dar_es_Salaam for day and time", () => {
    assert.equal(darDay(NOON), "2026-12-11");
    assert.equal(darTime(NOON), "12:00:00");
    // 22:30 UTC on the 11th is 01:30 on the 12th in Dar.
    assert.equal(darDay(Date.UTC(2026, 11, 11, 22, 30)), "2026-12-12");
  });

  it("is stale after 24 hours", () => {
    const snap = canteenSnap({}, NOON);
    assert.equal(isStale(snap, NOON + 23 * HOUR), false);
    assert.equal(isStale(snap, NOON + 24 * HOUR + 1), true);
    assert.equal(isStale(null, NOON), true);
  });
});

describe("decideSale", () => {
  it("accepts down to exactly minus the offline limit and refuses one shilling more", () => {
    // balance 500, limit 1000: 1500 lands on -1000.
    const ok = decideSale(canteenSnap(), [], UID, [{ id: "lunch", qty: 1 }], NOON);
    assert.equal(ok.ok, true);
    if (ok.ok) {
      assert.equal(ok.total, 1500);
      assert.equal(ok.balanceAfter, -1000);
      assert.equal(ok.sessionCode, "LUNCH");
      assert.deepEqual(ok.lines, [{ menu_item_id: "lunch", qty: 1, unit_price: 1500 }]);
    }
    const queued = [tap({ amount: 1500, meal_qty: 1, session_code: "LUNCH" })];
    const refused = decideSale(canteenSnap(), queued, UID, [{ id: "juice", qty: 1 }], NOON);
    assert.deepEqual(refused.ok ? null : refused.code, "OFFLINE_LIMIT_REACHED");
  });

  it("counts queued and later-confirmed taps, not rejected or earlier ones", () => {
    const snap = canteenSnap({ balance: 1000, offline_limit: 0 });
    const fetched = snap.fetched_at_local;
    const journal = [
      tap({ amount: 300, state: "QUEUED" }),
      tap({ amount: 200, state: "DONE", done_at_local: fetched + 1 }),
      tap({ amount: 9000, state: "DONE", done_at_local: fetched - 1 }),
      tap({ amount: 9000, state: "REJECTED", done_at_local: fetched + 1 }),
      tap({ amount: 9000, card_uid: "04A2000000BB" }),
      tap({ amount: 9000, kind: "daladala" }),
    ];
    const ok = decideSale(snap, journal, UID, juice(), NOON);
    assert.equal(ok.ok && ok.balanceAfter, 0);
    const no = decideSale(snap, journal, UID, juice(2), NOON);
    assert.equal(no.ok, false);
  });

  it("refuses unknown and blocked cards", () => {
    const unknown = decideSale(canteenSnap(), [], "04A2FFFFFFFF", juice(), NOON);
    assert.equal(unknown.ok ? null : unknown.code, "CARD_NOT_ON_TERMINAL");
    const blocked = decideSale(canteenSnap(), [], "04:ff:00:00:00:01", juice(), NOON);
    assert.equal(blocked.ok ? null : blocked.code, "CARD_BLOCKED");
  });

  it("refuses a disallowed item without saying why", () => {
    const r = decideSale(canteenSnap(), [], UID, [{ id: "peanut", qty: 1 }], NOON);
    assert.equal(r.ok, false);
    if (!r.ok) {
      assert.equal(r.code, "ITEM_NOT_ALLOWED");
      assert.equal(r.menuItemId, "peanut");
    }
  });

  it("enforces meal sessions", () => {
    const ten = NOON - 2 * HOUR;
    const outside = decideSale(canteenSnap(), [], UID, [{ id: "lunch", qty: 1 }], ten);
    assert.equal(outside.ok ? null : outside.code, "NO_MEAL_SESSION");
    // Snacks are fine at any time.
    assert.equal(decideSale(canteenSnap(), [], UID, juice(), ten).ok, true);

    const used = decideSale(canteenSnap({ sessions_used: ["LUNCH"], balance: 5000 }), [], UID, [{ id: "lunch", qty: 1 }], NOON);
    assert.equal(used.ok ? null : used.code, "MEAL_ALREADY_TAKEN");

    const queued = [tap({ amount: 1500, meal_qty: 1, session_code: "LUNCH" })];
    const again = decideSale(canteenSnap({ balance: 5000 }), queued, UID, [{ id: "lunch", qty: 1 }], NOON);
    assert.equal(again.ok ? null : again.code, "MEAL_ALREADY_TAKEN");

    const two = decideSale(canteenSnap({ balance: 5000 }), [], UID, [{ id: "lunch", qty: 2 }], NOON);
    assert.equal(two.ok ? null : two.code, "MEAL_ALREADY_TAKEN");
  });

  it("enforces the daily limit with snapshot and journal spending", () => {
    const snap = canteenSnap({ balance: 5000, daily_limit: 1000, spent_today: 400 });
    const journal = [tap({ amount: 500 })];
    const r = decideSale(snap, journal, UID, juice(), NOON);
    assert.equal(r.ok, false);
    if (!r.ok) {
      assert.equal(r.code, "DAILY_LIMIT_EXCEEDED");
      assert.equal(r.remainingToday, 100);
    }
  });

  it("resets the snapshot's today counters after midnight", () => {
    const snap = canteenSnap({ balance: 5000, daily_limit: 1000, spent_today: 1000, sessions_used: ["LUNCH"] });
    const tomorrowNoon = NOON + 24 * HOUR;
    const r = decideSale({ ...snap, fetched_at_local: tomorrowNoon - HOUR }, [], UID, [{ id: "lunch", qty: 1 }], tomorrowNoon);
    assert.equal(r.ok, false); // 1500 > daily limit 1000 regardless
    const s = decideSale({ ...snap, fetched_at_local: tomorrowNoon - HOUR }, [], UID, juice(), tomorrowNoon);
    assert.equal(s.ok, true);
  });

  it("refuses everything when stale", () => {
    const r = decideSale(canteenSnap({}, NOON - 25 * HOUR), [], UID, juice(), NOON);
    assert.equal(r.ok ? null : r.code, "STALE");
  });

  it("refuses an empty cart and unknown items", () => {
    assert.equal(decideSale(canteenSnap(), [], UID, [], NOON).ok, false);
    const r = decideSale(canteenSnap(), [], UID, [{ id: "ghost", qty: 1 }], NOON);
    assert.equal(r.ok ? null : r.code, "ITEM_UNAVAILABLE");
  });
});

describe("canteenLookup", () => {
  it("builds the cashier preview from the snapshot and journal", () => {
    const snap = canteenSnap({ balance: 3000, daily_limit: 2000, spent_today: 500 });
    const look = canteenLookup(snap, [tap({ amount: 300 })], UID, NOON);
    assert.equal(look.ok, true);
    if (look.ok) {
      assert.deepEqual(look.lookup, {
        first_name: "Asha",
        class_name: "Std 5",
        meals_balance: 2700,
        daily_limit: 2000,
        spent_today: 800,
        remaining_today: 1200,
        current_session: "LUNCH",
        meal_taken_this_session: false,
      });
    }
  });
});

// ---------------------------------------------------------------- daladala

function rideSnap(card: Partial<Record<string, unknown>> = {}, kind: "STAGE" | "FLAT" = "STAGE"): Stored<DaladalaSnapshot> {
  const bands =
    kind === "FLAT"
      ? [{ stages: 1, student_fare: 250 }]
      : [
          { stages: 1, student_fare: 200 },
          { stages: 2, student_fare: 300 },
          { stages: 3, student_fare: 400 },
        ];
  return {
    fetched_at_local: NOON - 10 * MIN,
    data: {
      issued_at: "2026-12-11T11:50:00+03:00",
      day: "2026-12-11",
      last_seq: 0,
      offline_window_hours: 24,
      route: {
        device: { id: "d1", label: "Conductor" },
        vehicle: { id: "v1", plate: "T123ABC" },
        operator: { id: "o1", name: "SACCO" },
        conductor: null,
        route: {
          id: "r1",
          latra_code: "R-1",
          origin: "Kimara",
          destination: "Posta",
          fare_kind: kind,
          stages: [
            { seq: 1, name: "Kimara" },
            { seq: 2, name: "Ubungo" },
            { seq: 3, name: "Magomeni" },
            { seq: 4, name: "Posta" },
            { seq: 5, name: "Kariakoo" },
          ],
          bands,
        },
        server_time: "2026-12-11T11:50:00+03:00",
      },
      cards: [
        {
          uid: UID,
          status: "ACTIVE",
          first_name: "Juma",
          balance: 1000,
          offline_limit: 500,
          ride_cap: null,
          spend_cap: null,
          rides_today: 0,
          spent_today: 0,
          last_ride_at: null,
          pass: null,
          ...card,
        } as DaladalaSnapshot["cards"][number],
      ],
    },
  };
}

const rideTap = (over: Partial<JournalTap>) => tap({ kind: "daladala", route_id: "r1", ...over });

describe("decideRide", () => {
  it("quotes by stages in either direction, clamped to the top band", () => {
    const a = decideRide(rideSnap(), [], UID, 1, 3, NOON);
    assert.equal(a.ok && a.fare, 300);
    const b = decideRide(rideSnap(), [], UID, 3, 1, NOON);
    assert.equal(b.ok && b.fare, 300);
    const c = decideRide(rideSnap(), [], UID, 1, 5, NOON);
    assert.equal(c.ok && c.fare, 400);
    assert.equal(c.ok && c.stages, 4);
    const flat = decideRide(rideSnap({}, "FLAT"), [], UID, 2, null, NOON);
    assert.equal(flat.ok && flat.fare, 250);
    const same = decideRide(rideSnap(), [], UID, 2, 2, NOON);
    assert.equal(same.ok ? null : same.code, "STAGE_INVALID");
    const missing = decideRide(rideSnap(), [], UID, 2, null, NOON);
    assert.equal(missing.ok ? null : missing.code, "STAGE_INVALID");
  });

  it("applies the offline limit", () => {
    // balance 1000, limit 500 -> may spend 1500.
    const journal = [rideTap({ amount: 1200, tapped_ms: NOON - 30 * MIN })];
    const ok = decideRide(rideSnap(), journal, UID, 1, 3, NOON);
    assert.equal(ok.ok && ok.balanceAfter, -500);
    const no = decideRide(rideSnap(), journal, UID, 1, 4, NOON);
    assert.equal(no.ok ? null : no.code, "OFFLINE_LIMIT_REACHED");
  });

  it("uses a pass valid today, and charges after it ends", () => {
    const pass = { id: "p1", valid_from: "2026-12-08", valid_to: "2026-12-11" };
    const r = decideRide(rideSnap({ pass }), [], UID, 1, 3, NOON);
    assert.ok(r.ok);
    if (r.ok) {
      assert.equal(r.fare, 0);
      assert.equal(r.passId, "p1");
      assert.equal(r.passValidTo, "2026-12-11");
    }
    const next = decideRide({ ...rideSnap({ pass }), fetched_at_local: NOON + 23 * HOUR }, [], UID, 1, 3, NOON + 24 * HOUR);
    assert.equal(next.ok && next.fare, 300);
  });

  it("enforces caps; pass rides count towards rides, not spend", () => {
    const capped = rideSnap({ ride_cap: 2, rides_today: 1 });
    const journal = [rideTap({ amount: 0, tapped_ms: NOON - 30 * MIN })];
    const r = decideRide(capped, journal, UID, 1, 3, NOON);
    assert.equal(r.ok, false);
    if (!r.ok) {
      assert.equal(r.code, "DAILY_LIMIT_EXCEEDED");
      assert.equal(r.cap, "RIDES");
    }
    const spend = rideSnap({ spend_cap: 500, spent_today: 200 });
    const s = decideRide(spend, [], UID, 1, 4, NOON);
    assert.equal(s.ok ? null : s.cap, "SPEND");
    const pass = { id: "p1", valid_from: "2026-12-08", valid_to: "2026-12-14" };
    const free = decideRide(rideSnap({ spend_cap: 100, spent_today: 100, pass }), [], UID, 1, 4, NOON);
    assert.equal(free.ok, true);
  });

  it("refuses a second tap within 2 minutes on this vehicle", () => {
    const recent = decideRide(rideSnap(), [rideTap({ amount: 300, tapped_ms: NOON - 60_000 })], UID, 1, 3, NOON);
    assert.equal(recent.ok ? null : recent.code, "RECENT_TAP");
    const fromSnap = decideRide(rideSnap({ last_ride_at: "2026-12-11T11:59:00+03:00" }), [], UID, 1, 3, NOON);
    assert.equal(fromSnap.ok ? null : fromSnap.code, "RECENT_TAP");
    const later = decideRide(rideSnap({ last_ride_at: "2026-12-11T11:57:00+03:00" }), [], UID, 1, 3, NOON);
    assert.equal(later.ok, true);
  });

  it("refuses with no route, and when stale", () => {
    const snap = rideSnap();
    snap.data.route.route = null;
    const r = decideRide(snap, [], UID, 1, 3, NOON);
    assert.equal(r.ok ? null : r.code, "NO_ROUTE");
    const stale = decideRide({ ...rideSnap(), fetched_at_local: NOON - 30 * HOUR }, [], UID, 1, 3, NOON);
    assert.equal(stale.ok ? null : stale.code, "STALE");
  });

  it("builds the conductor preview", () => {
    const look = rideLookup(rideSnap({ ride_cap: 3, rides_today: 1 }), [rideTap({ amount: 300, tapped_ms: NOON - 30 * MIN })], UID, 1, 3, NOON);
    assert.equal(look.ok, true);
    if (look.ok) {
      assert.equal(look.lookup.transit_balance, 700);
      assert.equal(look.lookup.fare, 300);
      assert.equal(look.lookup.rides_today, 2);
      assert.equal(look.lookup.rides_remaining_today, 1);
      assert.equal(look.lookup.recent_tap, false);
    }
  });
});
