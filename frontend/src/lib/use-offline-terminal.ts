"use client";

/**
 * Offline state of one terminal (spec 005 research R8): the stored snapshot, the journal, the
 * queue count, and the sync-then-refresh cycle. The cycle runs at start-up, when the browser
 * comes back online, every 5 minutes, after a queued tap, and on "Sync now".
 */

import { useCallback, useEffect, useState } from "react";
import { isStale } from "@/lib/offline/decide";
import { idbSupported } from "@/lib/offline/idb";
import { journal as readJournal, loadSnapshot, prune, subscribe } from "@/lib/offline/store";
import { runCycle, type CycleResult } from "@/lib/offline/sync";
import type { JournalTap, Kind, Stored } from "@/lib/offline/types";
import type { TerminalDevice } from "@/lib/terminal";

const EVERY_MS = 5 * 60_000;

export type OfflineTerminal<S> = {
  supported: boolean;
  snapshot: Stored<S> | null;
  journal: JournalTap[];
  queuedCount: number;
  lastCycle: CycleResult | null;
  syncing: boolean;
  stale: boolean;
  syncNow: () => Promise<CycleResult | null>;
  reload: () => Promise<void>;
};

export function useOfflineTerminal<S extends { offline_window_hours: number }>(
  kind: Kind,
  device: TerminalDevice | null | undefined,
): OfflineTerminal<S> {
  const supported = typeof window !== "undefined" && idbSupported();
  const [snapshot, setSnapshot] = useState<Stored<S> | null>(null);
  const [journal, setJournal] = useState<JournalTap[]>([]);
  const [lastCycle, setLastCycle] = useState<CycleResult | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [now, setNow] = useState(() => Date.now());

  const reload = useCallback(async () => {
    if (!supported) return;
    const [snap, rows] = await Promise.all([loadSnapshot<S>(kind), readJournal(kind)]);
    setSnapshot(snap);
    setJournal(rows);
    setNow(Date.now());
  }, [kind, supported]);

  const syncNow = useCallback(async () => {
    if (!supported || !device) return null;
    setSyncing(true);
    try {
      const result = await runCycle(kind, device);
      setLastCycle(result);
      return result;
    } finally {
      setSyncing(false);
      await reload();
    }
  }, [device, kind, reload, supported]);

  useEffect(() => {
    if (!supported) return;
    void prune().then(reload);
    return subscribe(() => void reload());
  }, [reload, supported]);

  useEffect(() => {
    if (!supported || !device) return;
    const first = window.setTimeout(() => void syncNow(), 0);
    const onOnline = () => void syncNow();
    window.addEventListener("online", onOnline);
    const timer = window.setInterval(() => {
      setNow(Date.now());
      if (navigator.onLine) void syncNow();
    }, EVERY_MS);
    return () => {
      window.clearTimeout(first);
      window.removeEventListener("online", onOnline);
      window.clearInterval(timer);
    };
  }, [device, supported, syncNow]);

  return {
    supported,
    snapshot,
    journal,
    queuedCount: journal.filter((t) => t.state === "QUEUED").length,
    lastCycle,
    syncing,
    stale: isStale(snapshot, now),
    syncNow,
    reload,
  };
}
