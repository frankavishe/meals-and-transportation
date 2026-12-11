"use client";

import { both, en, sw } from "@/lib/i18n";
import type { CycleResult } from "@/lib/offline/sync";

const time = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Africa/Dar_es_Salaam",
  hour: "2-digit",
  minute: "2-digit",
});

/** The terminal's offline state: connection, queue, last refresh and sync (spec 005 FR-004, FR-011). */
export function OfflineStatus({
  online,
  queuedCount,
  refreshedAt,
  lastCycle,
  syncing,
  stale,
  onSync,
}: {
  online: boolean;
  queuedCount: number;
  refreshedAt: number | null;
  lastCycle: CycleResult | null;
  syncing: boolean;
  stale: boolean;
  onSync: () => void;
}) {
  const tone = !online ? "bg-amber-100 text-amber-900" : queuedCount > 0 ? "bg-sky-50 text-sky-900" : "bg-zinc-50 text-zinc-700";
  return (
    <div className={`flex flex-col gap-1 px-4 py-2 text-xs ${tone}`} role="status">
      <div className="flex items-center justify-between gap-3">
        <span className="font-semibold">
          {online ? both("online") : both("offlineShort")} · {queuedCount} {en("waiting")} / {sw("waiting")}
        </span>
        <button
          type="button"
          className="rounded border border-current px-2 py-0.5 font-medium disabled:opacity-40"
          disabled={syncing || !online}
          onClick={onSync}
        >
          {syncing ? both("syncing") : both("syncNow")}
        </button>
      </div>
      <div className="flex flex-wrap gap-x-3 gap-y-0.5 opacity-80">
        <span>
          {refreshedAt ? `${en("refreshedAt")} ${time.format(refreshedAt)}` : both("neverRefreshed")}
        </span>
        {lastCycle && (
          <span>
            {en("lastSync")} {time.format(lastCycle.at)}: {lastCycle.posted} {en("posted")}
            {lastCycle.rejected > 0 && `, ${lastCycle.rejected} ${en("rejectedShort")}`}
            {lastCycle.error && ` (${lastCycle.error})`}
          </span>
        )}
      </div>
      {!online && <p>{both("offline")}</p>}
      {stale && (
        <p className="font-semibold text-red-800">
          {en("STALE")} / {sw("STALE")}
        </p>
      )}
    </div>
  );
}
