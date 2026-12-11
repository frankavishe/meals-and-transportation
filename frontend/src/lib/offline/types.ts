/**
 * Offline terminal data (spec 005): the server snapshot, the local journal of taps, and the
 * sync protocol. Type-only module, so the pure decision rules can import it under `node --test`.
 */

import type { DaladalaRoute, TerminalMenu } from "../terminal";

export type Kind = "canteen" | "daladala";

export type BlockedCard = { uid: string; status: "BLOCKED" };

export type CanteenCard = {
  uid: string;
  status: "ACTIVE";
  first_name: string;
  class_name: string;
  balance: number;
  offline_limit: number;
  daily_limit: number | null;
  spent_today: number;
  sessions_used: string[];
  disallowed_item_ids: string[];
};

export type PassBrief = { id: string; valid_from: string; valid_to: string };

export type DaladalaCard = {
  uid: string;
  status: "ACTIVE";
  first_name: string;
  balance: number;
  offline_limit: number;
  ride_cap: number | null;
  spend_cap: number | null;
  rides_today: number;
  spent_today: number;
  last_ride_at: string | null;
  pass: PassBrief | null;
};

type SnapshotBase = {
  issued_at: string;
  day: string;
  last_seq: number;
  offline_window_hours: number;
};

export type CanteenSnapshot = SnapshotBase & { menu: TerminalMenu; cards: (CanteenCard | BlockedCard)[] };
export type DaladalaSnapshot = SnapshotBase & { route: DaladalaRoute; cards: (DaladalaCard | BlockedCard)[] };

/** A snapshot as kept on the device, with the local time it was fetched (research R5). */
export type Stored<S> = { data: S; fetched_at_local: number };

export type TapState = "QUEUED" | "DONE" | "REJECTED";

export type SyncOutcome = "POSTED" | "POSTED_WITH_EXCEPTION" | "DUPLICATE" | "REJECTED";

export type SyncResult = {
  client_id: string;
  seq: number;
  outcome: SyncOutcome;
  id?: string | null;
  exceptions?: string[];
  code?: string | null;
  detail?: string | null;
};

export type SyncResponse = { synced_at: string; results: SyncResult[] };

/** What a terminal sends for one queued tap (contracts/api.md). */
export type CanteenTapBody = {
  card_uid: string;
  items: { menu_item_id: string; qty: number; unit_price: number }[];
};

export type DaladalaTapBody = {
  card_uid: string;
  route_id: string;
  boarding_seq: number;
  alighting_seq: number | null;
  fare: number;
  pass_id: string | null;
};

/**
 * One tap this terminal completed, online (seq null, DONE at once) or offline (QUEUED until the
 * server answers). The journal is what lets the terminal count its own spending that the
 * snapshot cannot include yet.
 */
export type JournalTap = {
  client_id: string;
  kind: Kind;
  seq: number | null;
  state: TapState;
  tapped_ms: number;
  snapshot_issued_at: string | null;
  card_uid: string;
  amount: number;
  meal_qty: number;
  session_code: string | null;
  route_id: string | null;
  body: CanteenTapBody | DaladalaTapBody | null;
  result: SyncResult | null;
  done_at_local: number | null;
};
