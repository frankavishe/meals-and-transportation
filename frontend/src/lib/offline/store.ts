"use client";

/**
 * The terminal's durable offline state (spec 005 research R5, R7): the last snapshot per
 * kind, the per-device sequence number, and the journal of taps.
 */

import { done, tx } from "./idb";
import type { Kind, JournalTap, Stored, SyncResult } from "./types";

const KEEP_DONE_MS = 2 * 24 * 3_600_000;

// ---------------------------------------------------------------- change events

const listeners = new Set<() => void>();

export function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function emit(): void {
  for (const listener of listeners) listener();
}

// ---------------------------------------------------------------- snapshot

export async function loadSnapshot<S>(kind: Kind): Promise<Stored<S> | null> {
  return tx(["meta"], "readonly", async (t) => {
    const value = await done(t.objectStore("meta").get(`snapshot:${kind}`));
    return (value as Stored<S> | undefined) ?? null;
  });
}

/** Save a fresh snapshot and make sure local sequence numbers never fall behind the server's. */
export async function saveSnapshot<S extends { last_seq: number }>(kind: Kind, data: S): Promise<Stored<S>> {
  const stored: Stored<S> = { data, fetched_at_local: Date.now() };
  await tx(["meta"], "readwrite", async (t) => {
    const meta = t.objectStore("meta");
    const seq = ((await done(meta.get(`seq:${kind}`))) as number | undefined) ?? 0;
    meta.put(Math.max(seq, data.last_seq), `seq:${kind}`);
    meta.put(stored, `snapshot:${kind}`);
  });
  emit();
  return stored;
}

// ---------------------------------------------------------------- journal

export type NewTap = Omit<JournalTap, "seq" | "state" | "result" | "done_at_local">;

/**
 * Queue an offline tap: the next sequence number and the journal row are written in ONE
 * transaction, so a number is never used twice and never lost (FR-009).
 */
export async function enqueue(tap: NewTap): Promise<JournalTap> {
  const row = await tx(["meta", "journal"], "readwrite", async (t) => {
    const meta = t.objectStore("meta");
    const seq = (((await done(meta.get(`seq:${tap.kind}`))) as number | undefined) ?? 0) + 1;
    meta.put(seq, `seq:${tap.kind}`);
    const full: JournalTap = { ...tap, seq, state: "QUEUED", result: null, done_at_local: null };
    t.objectStore("journal").add(full);
    return full;
  });
  emit();
  return row;
}

/** Record a tap the server confirmed online, so offline decisions can count it. */
export async function recordOnline(tap: NewTap): Promise<void> {
  const full: JournalTap = { ...tap, seq: null, state: "DONE", result: null, done_at_local: Date.now() };
  await tx(["journal"], "readwrite", (t) => {
    t.objectStore("journal").put(full);
  });
  emit();
}

export async function journal(kind: Kind): Promise<JournalTap[]> {
  return tx(["journal"], "readonly", async (t) => {
    const all = (await done(t.objectStore("journal").getAll())) as JournalTap[];
    return all.filter((row) => row.kind === kind);
  });
}

/** Queued taps of this kind in sequence order. */
export async function queued(kind: Kind): Promise<JournalTap[]> {
  return (await journal(kind)).filter((t) => t.state === "QUEUED").sort((a, b) => (a.seq ?? 0) - (b.seq ?? 0));
}

/** Apply the server's answers: posted or duplicate taps are DONE, rejected ones REJECTED. */
export async function markResults(results: SyncResult[]): Promise<void> {
  const now = Date.now();
  await tx(["journal"], "readwrite", async (t) => {
    const store = t.objectStore("journal");
    for (const result of results) {
      const row = (await done(store.get(result.client_id))) as JournalTap | undefined;
      if (!row || row.state !== "QUEUED") continue;
      store.put({ ...row, state: result.outcome === "REJECTED" ? "REJECTED" : "DONE", result, done_at_local: now });
    }
  });
  emit();
}

/** Drop confirmed and rejected taps older than 2 days (research R5). Queued taps always stay. */
export async function prune(): Promise<void> {
  const cutoff = Date.now() - KEEP_DONE_MS;
  await tx(["journal"], "readwrite", async (t) => {
    const store = t.objectStore("journal");
    const all = (await done(store.getAll())) as JournalTap[];
    for (const row of all) {
      if (row.state !== "QUEUED" && (row.done_at_local ?? 0) < cutoff) store.delete(row.client_id);
    }
  });
}
