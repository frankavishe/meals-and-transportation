"use client";

/**
 * The sync cycle (spec 005 research R8): send queued taps in batches of 100 in sequence
 * order, apply the answers, then refresh the snapshot. One cycle per kind at a time.
 */

import { ApiError } from "@/lib/api";
import { daladalaApi, terminalApi, type TerminalDevice } from "@/lib/terminal";
import { markResults, queued, saveSnapshot } from "./store";
import type { Kind, SyncResult } from "./types";

const BATCH = 100;

export type CycleResult = {
  at: number;
  posted: number;
  duplicates: number;
  rejected: number;
  exceptions: number;
  refreshed: boolean;
  error: string | null;
};

const running = new Map<Kind, Promise<CycleResult>>();

function api(kind: Kind) {
  return kind === "canteen" ? terminalApi : daladalaApi;
}

function tally(into: CycleResult, results: SyncResult[]): void {
  for (const r of results) {
    if (r.outcome === "POSTED") into.posted += 1;
    else if (r.outcome === "POSTED_WITH_EXCEPTION") {
      into.posted += 1;
      into.exceptions += 1;
    } else if (r.outcome === "DUPLICATE") into.duplicates += 1;
    else into.rejected += 1;
  }
}

async function cycle(kind: Kind, device: TerminalDevice): Promise<CycleResult> {
  const out: CycleResult = { at: Date.now(), posted: 0, duplicates: 0, rejected: 0, exceptions: 0, refreshed: false, error: null };
  try {
    // Always send at least one (possibly empty) batch: it reports the queue length.
    let before = Infinity;
    for (let first = true; ; first = false) {
      const waiting = await queued(kind);
      if (!first && waiting.length === 0) break;
      // Never spin: stop if the last batch moved nothing out of the queue.
      if (waiting.length >= before) break;
      before = waiting.length;
      const batch = waiting.slice(0, BATCH);
      const res = await api(kind).sync(device, {
        queue_length: waiting.length,
        taps: batch.map((t) => ({
          client_id: t.client_id,
          seq: t.seq,
          tapped_at: new Date(t.tapped_ms).toISOString(),
          snapshot_issued_at: t.snapshot_issued_at,
          ...t.body,
        })),
      });
      await markResults(res.results);
      tally(out, res.results);
      if (batch.length < BATCH) break;
    }
    const data = await api(kind).offlineData(device);
    await saveSnapshot(kind, data);
    out.refreshed = true;
  } catch (e) {
    out.error = e instanceof ApiError ? e.code : "ERROR";
  }
  out.at = Date.now();
  return out;
}

/** Run one sync-then-refresh cycle; a call while one is running joins it. */
export function runCycle(kind: Kind, device: TerminalDevice): Promise<CycleResult> {
  const current = running.get(kind);
  if (current) return current;
  const next = cycle(kind, device).finally(() => running.delete(kind));
  running.set(kind, next);
  return next;
}
