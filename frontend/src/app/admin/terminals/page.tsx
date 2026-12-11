"use client";

import Link from "next/link";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { ErrorText, Field, L, Section, buttonClass, inputClass, subtleButtonClass } from "@/app/admin/ui";
import {
  type DeviceSync,
  type ExceptionPage,
  type NegativeBalance,
  type OfflineException,
  type RejectionPage,
  offlineApi,
} from "@/lib/api";
import { formatBalance, formatDateTime, formatTzs } from "@/lib/format";
import { both, en, hasLabel } from "@/lib/i18n";
import { errorMessage } from "@/lib/idempotency";

const PAGE_SIZE = 20;

/** Offline terminals (spec 005 US5): limits, sync status, exceptions, rejections, debts. */
export default function AdminTerminalsPage() {
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const refresh = useCallback(() => setVersion((v) => v + 1), []);

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold tracking-tight">
          <L k="terminals" />
        </h1>
        <button type="button" className={subtleButtonClass} onClick={refresh}>
          {both("retry")}
        </button>
      </div>
      <ErrorText error={error} />
      <Limits onError={setError} />
      <Devices version={version} onError={setError} />
      <Exceptions version={version} onError={setError} onChanged={refresh} />
      <Rejections version={version} onError={setError} />
      <Negative version={version} onError={setError} />
    </div>
  );
}

function codeLabel(code: string): string {
  return hasLabel(code) ? en(code) : code;
}

function Limits({ onError }: { onError: (e: string | null) => void }) {
  const [meals, setMeals] = useState("");
  const [transit, setTransit] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    let cancelled = false;
    offlineApi
      .limits()
      .then((l) => {
        if (cancelled) return;
        setMeals(String(l.meals));
        setTransit(String(l.transit));
      })
      .catch((e) => !cancelled && onError(errorMessage(e)));
    return () => {
      cancelled = true;
    };
  }, [onError]);

  const valid = /^\d+$/.test(meals) && /^\d+$/.test(transit);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setSaved(false);
    try {
      const l = await offlineApi.setLimits({ meals: Number(meals), transit: Number(transit) });
      setMeals(String(l.meals));
      setTransit(String(l.transit));
      setSaved(true);
      onError(null);
    } catch (err) {
      onError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section title="offlineLimits">
      <p className="mb-3 text-sm text-zinc-600">{both("offlineLimitHelp")}</p>
      <form onSubmit={submit} className="flex flex-wrap items-end gap-3">
        <Field label="meals">
          <input className={inputClass} inputMode="numeric" value={meals} onChange={(e) => setMeals(e.target.value)} />
        </Field>
        <Field label="transit">
          <input className={inputClass} inputMode="numeric" value={transit} onChange={(e) => setTransit(e.target.value)} />
        </Field>
        <button type="submit" className={buttonClass} disabled={busy || !valid}>
          {both("save")}
        </button>
        {saved && <span className="text-sm text-emerald-700">✓</span>}
      </form>
    </Section>
  );
}

function Devices({ version, onError }: { version: number; onError: (e: string | null) => void }) {
  const [devices, setDevices] = useState<DeviceSync[] | null>(null);

  useEffect(() => {
    let cancelled = false;
    offlineApi
      .devices()
      .then((d) => !cancelled && setDevices(d))
      .catch((e) => !cancelled && onError(errorMessage(e)));
    return () => {
      cancelled = true;
    };
  }, [version, onError]);

  return (
    <Section title="syncStatus">
      {!devices || devices.length === 0 ? (
        <p className="text-sm text-zinc-500">{both(devices ? "empty" : "loading")}</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-zinc-500">
              <tr>
                <th className="py-2 pr-3 font-medium">{both("device")}</th>
                <th className="py-2 pr-3 font-medium">{both("lastRefresh")}</th>
                <th className="py-2 pr-3 font-medium">{both("lastSync")}</th>
                <th className="py-2 pr-3 text-right font-medium">{both("queue")}</th>
                <th className="py-2 pr-3 text-right font-medium">{both("highestSeq")}</th>
                <th className="py-2 pr-3 font-medium">{both("gaps")}</th>
                <th className="py-2 text-right font-medium">{both("exceptions")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100">
              {devices.map((d) => (
                <tr key={d.id} className={`align-top ${d.lagging ? "bg-amber-50" : ""}`}>
                  <td className="py-2 pr-3">
                    <span className="font-medium">{d.label}</span>
                    <span className="block text-xs text-zinc-500">
                      {d.kind === "CANTEEN" ? both("canteen") : "Daladala"} · {d.place}
                      {d.status !== "ACTIVE" && ` · ${d.status}`}
                    </span>
                    {d.lagging && (
                      <span className="mt-1 inline-block rounded bg-amber-200 px-1.5 text-xs font-semibold text-amber-900">
                        {both("lagging")}
                      </span>
                    )}
                  </td>
                  <td className="py-2 pr-3 text-zinc-600">{d.last_refresh_at ? formatDateTime(d.last_refresh_at) : "—"}</td>
                  <td className="py-2 pr-3 text-zinc-600">{d.last_sync_at ? formatDateTime(d.last_sync_at) : "—"}</td>
                  <td className="py-2 pr-3 text-right tabular-nums">{d.reported_queue_length}</td>
                  <td className="py-2 pr-3 text-right tabular-nums">{d.max_seq}</td>
                  <td className="py-2 pr-3 font-mono text-xs">
                    {d.gap_count === 0 ? "—" : d.gaps.join(", ") + (d.gap_count > d.gaps.length ? ` … (${d.gap_count})` : "")}
                  </td>
                  <td className="py-2 text-right tabular-nums">
                    {d.open_exceptions}
                    {d.rejected_count > 0 && (
                      <span className="block text-xs text-red-700">
                        {d.rejected_count} {en("rejectedShort")}
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Section>
  );
}

function Pager({ page, total, onPage }: { page: number; total: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  if (pages <= 1) return null;
  return (
    <div className="mt-3 flex items-center justify-end gap-2 text-sm">
      <button type="button" className={subtleButtonClass} disabled={page <= 1} onClick={() => onPage(page - 1)}>
        {both("previous")}
      </button>
      <span className="text-zinc-500">
        {page} / {pages}
      </span>
      <button type="button" className={subtleButtonClass} disabled={page >= pages} onClick={() => onPage(page + 1)}>
        {both("next")}
      </button>
    </div>
  );
}

function Exceptions({
  version,
  onError,
  onChanged,
}: {
  version: number;
  onError: (e: string | null) => void;
  onChanged: () => void;
}) {
  const [status, setStatus] = useState<"OPEN" | "REVIEWED" | "">("OPEN");
  const [day, setDay] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<ExceptionPage | null>(null);

  useEffect(() => {
    let cancelled = false;
    offlineApi
      .exceptions({ status, day: day || undefined, page, page_size: PAGE_SIZE })
      .then((d) => !cancelled && setData(d))
      .catch((e) => !cancelled && onError(errorMessage(e)));
    return () => {
      cancelled = true;
    };
  }, [status, day, page, version, onError]);

  return (
    <Section
      title="exceptions"
      aside={
        <div className="flex flex-wrap gap-2">
          <input
            type="date"
            className={inputClass}
            value={day}
            aria-label={both("date")}
            onChange={(e) => {
              setDay(e.target.value);
              setPage(1);
            }}
          />
          <select
            className={inputClass}
            value={status}
            onChange={(e) => {
              setStatus(e.target.value as "OPEN" | "REVIEWED" | "");
              setPage(1);
            }}
          >
            <option value="OPEN">{both("open")}</option>
            <option value="REVIEWED">{both("reviewed")}</option>
            <option value="">{both("allStatuses")}</option>
          </select>
        </div>
      }
    >
      {!data || data.items.length === 0 ? (
        <p className="text-sm text-zinc-500">{both(data ? "empty" : "loading")}</p>
      ) : (
        <ul className="divide-y divide-zinc-100">
          {data.items.map((x) => (
            <ExceptionRow key={x.id} item={x} onError={onError} onChanged={onChanged} />
          ))}
        </ul>
      )}
      {data && <Pager page={page} total={data.total} onPage={setPage} />}
    </Section>
  );
}

function ExceptionRow({
  item,
  onError,
  onChanged,
}: {
  item: OfflineException;
  onError: (e: string | null) => void;
  onChanged: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await offlineApi.review(item.id, note.trim());
      setOpen(false);
      onError(null);
      onChanged();
    } catch (err) {
      onError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="flex flex-col gap-1 py-3 text-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span>
          <Link href={`/admin/students/${item.student_id}`} className="font-medium text-emerald-700 hover:underline">
            {item.student_name}
          </Link>{" "}
          · {item.kind === "SALE" ? both("canteen") : "Daladala"} · {item.device_label}
        </span>
        <span className="tabular-nums font-semibold">{formatTzs(item.amount)}</span>
      </div>
      <div className="flex flex-wrap gap-1">
        {item.codes.map((c) => (
          <span key={c} className="rounded bg-red-50 px-1.5 py-0.5 text-xs font-medium text-red-800" title={c}>
            {codeLabel(c)}
          </span>
        ))}
        {item.record_status === "VOIDED" && (
          <span className="rounded bg-zinc-100 px-1.5 py-0.5 text-xs font-medium text-zinc-600">{both("VOIDED")}</span>
        )}
      </div>
      <p className="text-xs text-zinc-500">
        {formatDateTime(item.tapped_at)}
        {item.synced_at && ` → ${en("lastSync")} ${formatDateTime(item.synced_at)}`}
      </p>
      {item.status === "REVIEWED" ? (
        <p className="text-xs text-zinc-600">
          ✓ {both("reviewed")}
          {item.reviewed_at && ` ${formatDateTime(item.reviewed_at)}`}: {item.note}
        </p>
      ) : open ? (
        <form onSubmit={submit} className="flex max-w-md gap-2">
          <input
            className={`${inputClass} flex-1`}
            placeholder={both("note")}
            aria-label={both("note")}
            value={note}
            maxLength={300}
            onChange={(e) => setNote(e.target.value)}
            autoFocus
          />
          <button type="submit" className={buttonClass} disabled={busy || !note.trim()}>
            {both("review")}
          </button>
          <button type="button" className={subtleButtonClass} onClick={() => setOpen(false)}>
            {both("cancel")}
          </button>
        </form>
      ) : (
        <button type="button" className={`${subtleButtonClass} w-fit`} onClick={() => setOpen(true)}>
          {both("review")}
        </button>
      )}
    </li>
  );
}

function Rejections({ version, onError }: { version: number; onError: (e: string | null) => void }) {
  const [page, setPage] = useState(1);
  const [data, setData] = useState<RejectionPage | null>(null);

  useEffect(() => {
    let cancelled = false;
    offlineApi
      .rejections({ page, page_size: PAGE_SIZE })
      .then((d) => !cancelled && setData(d))
      .catch((e) => !cancelled && onError(errorMessage(e)));
    return () => {
      cancelled = true;
    };
  }, [page, version, onError]);

  return (
    <Section title="rejections">
      {!data || data.items.length === 0 ? (
        <p className="text-sm text-zinc-500">{both(data ? "empty" : "loading")}</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-zinc-500">
              <tr>
                <th className="py-2 pr-3 font-medium">{both("date")}</th>
                <th className="py-2 pr-3 font-medium">{both("device")}</th>
                <th className="py-2 pr-3 text-right font-medium">#</th>
                <th className="py-2 font-medium">{both("reason")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100">
              {data.items.map((r) => (
                <tr key={r.id} className="align-top">
                  <td className="py-2 pr-3 text-zinc-600">{formatDateTime(r.tapped_at)}</td>
                  <td className="py-2 pr-3">{r.device_label}</td>
                  <td className="py-2 pr-3 text-right tabular-nums">{r.seq}</td>
                  <td className="py-2">
                    <span className="font-medium" title={r.code}>
                      {codeLabel(r.code)}
                    </span>
                    {r.detail && <span className="block text-xs text-zinc-500">{r.detail}</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data && <Pager page={page} total={data.total} onPage={setPage} />}
    </Section>
  );
}

function Negative({ version, onError }: { version: number; onError: (e: string | null) => void }) {
  const [rows, setRows] = useState<NegativeBalance[] | null>(null);

  useEffect(() => {
    let cancelled = false;
    offlineApi
      .negativeBalances()
      .then((r) => !cancelled && setRows(r))
      .catch((e) => !cancelled && onError(errorMessage(e)));
    return () => {
      cancelled = true;
    };
  }, [version, onError]);

  return (
    <Section title="negativeBalances">
      {!rows || rows.length === 0 ? (
        <p className="text-sm text-zinc-500">{both(rows ? "empty" : "loading")}</p>
      ) : (
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-zinc-500">
            <tr>
              <th className="py-2 pr-3 font-medium">{both("student")}</th>
              <th className="py-2 pr-3 text-right font-medium">{both("meals")}</th>
              <th className="py-2 text-right font-medium">{both("transit")}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-100">
            {rows.map((r) => (
              <tr key={r.student_id}>
                <td className="py-2 pr-3">
                  <Link href={`/admin/students/${r.student_id}`} className="text-emerald-700 hover:underline">
                    {r.full_name}
                  </Link>
                  <span className="block text-xs text-zinc-500">{r.class_name}</span>
                </td>
                <td className={`py-2 pr-3 text-right tabular-nums ${r.meals < 0 ? "text-red-700" : ""}`}>{formatBalance(r.meals)}</td>
                <td className={`py-2 text-right tabular-nums ${r.transit < 0 ? "text-red-700" : ""}`}>{formatBalance(r.transit)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Section>
  );
}
