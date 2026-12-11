/**
 * The terminal's offline rules (spec 005 US2, research R5). Pure: no React, DOM or storage,
 * so `node --test` covers every rule.
 *
 * A tap offline is decided from the last snapshot plus the terminal's own journal. Journal
 * taps the snapshot cannot include yet ("unreflected": queued, or confirmed after the
 * snapshot was fetched) are added to the card's spending, today's counters and last ride.
 * The same rules apply as online, plus the offline floor: balance − queued − amount ≥ −limit.
 */

import type {
  BlockedCard,
  CanteenCard,
  CanteenSnapshot,
  DaladalaCard,
  DaladalaSnapshot,
  JournalTap,
  Kind,
  Stored,
} from "./types.ts";

const HOUR_MS = 3_600_000;
const RECENT_TAP_MS = 120_000;
const TZ = "Africa/Dar_es_Salaam";

export type Refusal = {
  ok: false;
  code:
    | "STALE"
    | "CARD_NOT_ON_TERMINAL"
    | "CARD_BLOCKED"
    | "ITEM_UNAVAILABLE"
    | "ITEM_NOT_ALLOWED"
    | "NO_MEAL_SESSION"
    | "MEAL_ALREADY_TAKEN"
    | "DAILY_LIMIT_EXCEEDED"
    | "OFFLINE_LIMIT_REACHED"
    | "NO_ROUTE"
    | "STAGE_INVALID"
    | "RECENT_TAP"
    | "EMPTY_CART";
  menuItemId?: string;
  remainingToday?: number;
  cap?: "RIDES" | "SPEND";
};

const refuse = (code: Refusal["code"], extra: Omit<Refusal, "ok" | "code"> = {}): Refusal => ({ ok: false, code, ...extra });

// ---------------------------------------------------------------- helpers

/** NFC UID as uppercase hex without separators, 8-20 characters (as the server stores it). */
export function normaliseUid(raw: string): string | null {
  const uid = (raw ?? "").replace(/[\s:-]/g, "").toUpperCase();
  return /^[0-9A-F]{8,20}$/.test(uid) ? uid : null;
}

const dayFormat = new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" });
const timeFormat = new Intl.DateTimeFormat("en-GB", {
  timeZone: TZ,
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});

/** The calendar day in Dar es Salaam, "YYYY-MM-DD". */
export function darDay(ms: number): string {
  return dayFormat.format(ms);
}

/** The wall-clock time in Dar es Salaam, "HH:MM:SS". */
export function darTime(ms: number): string {
  return timeFormat.format(ms);
}

/** True when there is no snapshot or it is older than the offline window (FR-005). */
export function isStale(stored: Stored<{ offline_window_hours: number }> | null, nowMs: number): boolean {
  if (!stored) return true;
  return nowMs - stored.fetched_at_local > stored.data.offline_window_hours * HOUR_MS;
}

/** Journal taps of this card that the snapshot does not include (research R5). */
export function unreflected(journal: JournalTap[], stored: Stored<unknown>, kind: Kind, uid: string): JournalTap[] {
  return journal.filter(
    (t) =>
      t.kind === kind &&
      t.card_uid === uid &&
      t.state !== "REJECTED" &&
      (t.state === "QUEUED" || t.done_at_local === null || t.done_at_local > stored.fetched_at_local),
  );
}

const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0);

type Found<C> = { ok: true; card: C; uid: string } | Refusal;

function findCard<C extends { uid: string; status: "ACTIVE" }>(
  stored: Stored<{ offline_window_hours: number; cards: (C | BlockedCard)[] }> | null,
  rawUid: string,
  nowMs: number,
): Found<C> {
  if (!stored || isStale(stored, nowMs)) return refuse("STALE");
  const uid = normaliseUid(rawUid);
  const card = uid ? stored.data.cards.find((c) => c.uid === uid) : undefined;
  if (!uid || !card) return refuse("CARD_NOT_ON_TERMINAL");
  if (card.status !== "ACTIVE") return refuse("CARD_BLOCKED");
  return { ok: true, card: card as C, uid };
}

/** Today's totals: the snapshot's counters if it is from today, plus unreflected taps today. */
function today(snapshotDay: string, nowMs: number, extra: JournalTap[]) {
  const day = darDay(nowMs);
  return { sameDay: snapshotDay === day, todays: extra.filter((t) => darDay(t.tapped_ms) === day) };
}

// ---------------------------------------------------------------- canteen

type Session = { code: string; start_time: string; end_time: string };

function currentSession(sessions: Session[], nowMs: number): Session | null {
  const t = darTime(nowMs);
  return sessions.find((s) => s.start_time.slice(0, 8) <= t && t < s.end_time.slice(0, 8)) ??
    // An end time like 23:59:59.999 covers the last second of the day.
    sessions.find((s) => s.start_time.slice(0, 8) <= t && s.end_time.length > 8 && t <= s.end_time.slice(0, 8)) ??
    null;
}

type CanteenState = {
  card: CanteenCard;
  uid: string;
  balance: number;
  queued: number;
  spentToday: number;
  sessionsUsed: Set<string>;
  current: Session | null;
};

function canteenState(stored: Stored<CanteenSnapshot>, journal: JournalTap[], card: CanteenCard, uid: string, nowMs: number): CanteenState {
  const extra = unreflected(journal, stored, "canteen", uid);
  const { sameDay, todays } = today(stored.data.day, nowMs, extra);
  const sessionsUsed = new Set(sameDay ? card.sessions_used : []);
  for (const t of todays) if (t.meal_qty > 0 && t.session_code) sessionsUsed.add(t.session_code);
  const queued = sum(extra.map((t) => t.amount));
  return {
    card,
    uid,
    balance: card.balance - queued,
    queued,
    spentToday: (sameDay ? card.spent_today : 0) + sum(todays.map((t) => t.amount)),
    sessionsUsed,
    current: currentSession(stored.data.menu.sessions, nowMs),
  };
}

export type OfflineLookup = {
  first_name: string;
  class_name: string;
  meals_balance: number;
  daily_limit: number | null;
  spent_today: number;
  remaining_today: number | null;
  current_session: string | null;
  meal_taken_this_session: boolean;
};

export function canteenLookup(
  stored: Stored<CanteenSnapshot> | null,
  journal: JournalTap[],
  rawUid: string,
  nowMs: number,
): { ok: true; uid: string; lookup: OfflineLookup } | Refusal {
  const found = findCard<CanteenCard>(stored, rawUid, nowMs);
  if (!found.ok) return found;
  const s = canteenState(stored!, journal, found.card, found.uid, nowMs);
  const limit = found.card.daily_limit;
  return {
    ok: true,
    uid: found.uid,
    lookup: {
      first_name: found.card.first_name,
      class_name: found.card.class_name,
      meals_balance: s.balance,
      daily_limit: limit,
      spent_today: s.spentToday,
      remaining_today: limit === null ? null : Math.max(limit - s.spentToday, 0),
      current_session: s.current?.code ?? null,
      meal_taken_this_session: s.current ? s.sessionsUsed.has(s.current.code) : false,
    },
  };
}

export type SaleDecision = {
  ok: true;
  uid: string;
  total: number;
  balanceAfter: number;
  sessionCode: string | null;
  mealQty: number;
  lines: { menu_item_id: string; qty: number; unit_price: number }[];
};

export function decideSale(
  stored: Stored<CanteenSnapshot> | null,
  journal: JournalTap[],
  rawUid: string,
  cart: { id: string; qty: number }[],
  nowMs: number,
): SaleDecision | Refusal {
  const found = findCard<CanteenCard>(stored, rawUid, nowMs);
  if (!found.ok) return found;
  if (cart.length === 0) return refuse("EMPTY_CART");
  const menu = new Map(stored!.data.menu.items.map((i) => [i.id, i]));
  const lines = [];
  for (const { id, qty } of cart) {
    const item = menu.get(id);
    if (!item) return refuse("ITEM_UNAVAILABLE", { menuItemId: id });
    lines.push({ item, qty });
  }
  const card = found.card;
  const s = canteenState(stored!, journal, card, found.uid, nowMs);

  // The same order as the server: allergens, session, one meal, daily limit; then the floor.
  const banned = lines.find(({ item }) => card.disallowed_item_ids.includes(item.id));
  if (banned) return refuse("ITEM_NOT_ALLOWED", { menuItemId: banned.item.id });

  const mealQty = sum(lines.filter(({ item }) => item.is_meal).map(({ qty }) => qty));
  if (mealQty > 0) {
    if (!s.current) return refuse("NO_MEAL_SESSION");
    if ((s.sessionsUsed.has(s.current.code) ? 1 : 0) + mealQty > 1) return refuse("MEAL_ALREADY_TAKEN");
  }

  const total = sum(lines.map(({ item, qty }) => item.price * qty));
  if (card.daily_limit !== null && s.spentToday + total > card.daily_limit) {
    return refuse("DAILY_LIMIT_EXCEEDED", { remainingToday: Math.max(card.daily_limit - s.spentToday, 0) });
  }
  if (s.balance - total < -card.offline_limit) return refuse("OFFLINE_LIMIT_REACHED");

  return {
    ok: true,
    uid: found.uid,
    total,
    balanceAfter: s.balance - total,
    sessionCode: s.current?.code ?? null,
    mealQty,
    lines: lines.map(({ item, qty }) => ({ menu_item_id: item.id, qty, unit_price: item.price })),
  };
}

// ---------------------------------------------------------------- daladala

type Quote = { ok: true; stages: number; fare: number } | Refusal;

/** The fare engine (backend `app/services/fares.py`): bands by stages, highest band for longer rides. */
export function quote(route: NonNullable<DaladalaSnapshot["route"]["route"]>, boarding: number, alighting: number | null): Quote {
  const count = route.stages.length;
  const valid = (seq: number) => Number.isInteger(seq) && seq >= 1 && seq <= count;
  if (!valid(boarding)) return refuse("STAGE_INVALID");
  let stages = 1;
  if (alighting === null) {
    if (route.fare_kind !== "FLAT") return refuse("STAGE_INVALID");
  } else {
    if (!valid(alighting) || alighting === boarding) return refuse("STAGE_INVALID");
    stages = Math.abs(alighting - boarding);
  }
  const bands = new Map(route.bands.map((b) => [b.stages, b.student_fare]));
  const top = Math.max(...route.bands.map((b) => b.stages));
  const fare = route.fare_kind === "FLAT" ? bands.get(1) : bands.get(Math.min(stages, top));
  if (fare === undefined) return refuse("NO_ROUTE");
  return { ok: true, stages, fare };
}

type RideState = {
  balance: number;
  ridesToday: number;
  spentToday: number;
  lastRideMs: number | null;
  pass: DaladalaCard["pass"];
};

function rideState(stored: Stored<DaladalaSnapshot>, journal: JournalTap[], card: DaladalaCard, uid: string, nowMs: number): RideState {
  const extra = unreflected(journal, stored, "daladala", uid);
  const { sameDay, todays } = today(stored.data.day, nowMs, extra);
  const day = darDay(nowMs);
  const pass = card.pass && card.pass.valid_from <= day && day <= card.pass.valid_to ? card.pass : null;
  const times = todays.map((t) => t.tapped_ms);
  if (sameDay && card.last_ride_at) times.push(Date.parse(card.last_ride_at));
  return {
    balance: card.balance - sum(extra.map((t) => t.amount)),
    ridesToday: (sameDay ? card.rides_today : 0) + todays.length,
    spentToday: (sameDay ? card.spent_today : 0) + sum(todays.map((t) => t.amount)),
    lastRideMs: times.length ? Math.max(...times) : null,
    pass,
  };
}

export type RideDecision = {
  ok: true;
  uid: string;
  routeId: string;
  stages: number;
  fare: number;
  passId: string | null;
  passValidTo: string | null;
  balanceAfter: number;
};

export function decideRide(
  stored: Stored<DaladalaSnapshot> | null,
  journal: JournalTap[],
  rawUid: string,
  boarding: number,
  alighting: number | null,
  nowMs: number,
): RideDecision | Refusal {
  if (!stored || isStale(stored, nowMs)) return refuse("STALE");
  const route = stored.data.route.route;
  if (!route) return refuse("NO_ROUTE");
  const q = quote(route, boarding, alighting);
  if (!q.ok) return q;
  const found = findCard<DaladalaCard>(stored, rawUid, nowMs);
  if (!found.ok) return found;
  const card = found.card;
  const s = rideState(stored, journal, card, found.uid, nowMs);

  // The same order as the server: recent tap, pass, ride cap, spend cap; then the floor.
  if (s.lastRideMs !== null && nowMs - s.lastRideMs < RECENT_TAP_MS && s.lastRideMs <= nowMs) return refuse("RECENT_TAP");
  const fare = s.pass ? 0 : q.fare;
  if (card.ride_cap !== null && s.ridesToday + 1 > card.ride_cap) {
    return refuse("DAILY_LIMIT_EXCEEDED", { cap: "RIDES", remainingToday: 0 });
  }
  if (fare > 0 && card.spend_cap !== null && s.spentToday + fare > card.spend_cap) {
    return refuse("DAILY_LIMIT_EXCEEDED", { cap: "SPEND", remainingToday: Math.max(card.spend_cap - s.spentToday, 0) });
  }
  if (fare > 0 && s.balance - fare < -card.offline_limit) return refuse("OFFLINE_LIMIT_REACHED");

  return {
    ok: true,
    uid: found.uid,
    routeId: route.id,
    stages: q.stages,
    fare,
    passId: s.pass?.id ?? null,
    passValidTo: s.pass?.valid_to ?? null,
    balanceAfter: s.balance - fare,
  };
}

export type OfflineRideLookup = {
  first_name: string;
  transit_balance: number;
  stages: number;
  fare: number;
  pass_valid_to: string | null;
  rides_today: number;
  rides_remaining_today: number | null;
  spend_remaining_today: number | null;
  recent_tap: boolean;
};

export function rideLookup(
  stored: Stored<DaladalaSnapshot> | null,
  journal: JournalTap[],
  rawUid: string,
  boarding: number,
  alighting: number | null,
  nowMs: number,
): { ok: true; uid: string; lookup: OfflineRideLookup } | Refusal {
  if (!stored || isStale(stored, nowMs)) return refuse("STALE");
  const route = stored.data.route.route;
  if (!route) return refuse("NO_ROUTE");
  const q = quote(route, boarding, alighting);
  if (!q.ok) return q;
  const found = findCard<DaladalaCard>(stored, rawUid, nowMs);
  if (!found.ok) return found;
  const card = found.card;
  const s = rideState(stored, journal, card, found.uid, nowMs);
  return {
    ok: true,
    uid: found.uid,
    lookup: {
      first_name: card.first_name,
      transit_balance: s.balance,
      stages: q.stages,
      fare: s.pass ? 0 : q.fare,
      pass_valid_to: s.pass?.valid_to ?? null,
      rides_today: s.ridesToday,
      rides_remaining_today: card.ride_cap === null ? null : Math.max(card.ride_cap - s.ridesToday, 0),
      spend_remaining_today: card.spend_cap === null ? null : Math.max(card.spend_cap - s.spentToday, 0),
      recent_tap: s.lastRideMs !== null && nowMs - s.lastRideMs < RECENT_TAP_MS,
    },
  };
}
