"use client";

import { type FormEvent, useCallback, useEffect, useState } from "react";
import { ErrorText, L, Section, buttonClass, inputClass, subtleButtonClass } from "@/app/admin/ui";
import { type AdminSale, type Canteen, type SalePage, type SaleStatus, api } from "@/lib/api";
import { formatDateTime, formatTzs } from "@/lib/format";
import { both } from "@/lib/i18n";
import { errorMessage, useIdempotencyKey } from "@/lib/idempotency";

const PAGE_SIZE = 20;
const STATUSES: SaleStatus[] = ["POSTED", "VOIDED"];

export default function AdminSalesPage() {
  const [canteens, setCanteens] = useState<Canteen[]>([]);
  const [canteenId, setCanteenId] = useState("");
  const [day, setDay] = useState("");
  const [status, setStatus] = useState<SaleStatus | "">("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<SalePage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const refresh = useCallback(() => setVersion((v) => v + 1), []);

  useEffect(() => {
    let cancelled = false;
    api
      .canteens()
      .then((c) => !cancelled && setCanteens(c))
      .catch((e) => !cancelled && setError(errorMessage(e)));
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    api
      .sales({ canteen_id: canteenId || undefined, date: day || undefined, status, page, page_size: PAGE_SIZE })
      .then((d) => !cancelled && (setData(d), setError(null)))
      .catch((e) => !cancelled && setError(errorMessage(e)));
    return () => {
      cancelled = true;
    };
  }, [canteenId, day, status, page, version]);

  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;
  const filter = <T,>(set: (v: T) => void) => (v: T) => {
    set(v);
    setPage(1);
  };

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-semibold tracking-tight">
        <L k="sales" />
      </h1>
      <ErrorText error={error} />
      <Section
        title="sales"
        aside={
          <div className="flex flex-wrap gap-2">
            <select className={inputClass} value={canteenId} onChange={(e) => filter(setCanteenId)(e.target.value)}>
              <option value="">{both("allCanteens")}</option>
              {canteens.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
            <input
              type="date"
              className={inputClass}
              value={day}
              onChange={(e) => filter(setDay)(e.target.value)}
              aria-label={both("date")}
            />
            <select
              className={inputClass}
              value={status}
              onChange={(e) => filter(setStatus)(e.target.value as SaleStatus | "")}
            >
              <option value="">{both("allStatuses")}</option>
              {STATUSES.map((s) => (
                <option key={s} value={s}>
                  {both(s)}
                </option>
              ))}
            </select>
          </div>
        }
      >
        {!data || data.items.length === 0 ? (
          <p className="text-sm text-zinc-500">{both(data ? "empty" : "loading")}</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-zinc-500">
                <tr>
                  <th className="py-2 pr-3 font-medium">{both("date")}</th>
                  <th className="py-2 pr-3 font-medium">{both("student")}</th>
                  <th className="py-2 pr-3 font-medium">{both("device")}</th>
                  <th className="py-2 pr-3 font-medium">{both("items")}</th>
                  <th className="py-2 pr-3 text-right font-medium">{both("total")}</th>
                  <th className="py-2 font-medium">{both("status")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-100">
                {data.items.map((sale) => (
                  <SaleRow key={sale.id} sale={sale} onVoided={refresh} onError={setError} />
                ))}
              </tbody>
            </table>
          </div>
        )}
        {pages > 1 && (
          <div className="mt-3 flex items-center justify-end gap-2 text-sm">
            <button type="button" className={subtleButtonClass} disabled={page <= 1} onClick={() => setPage(page - 1)}>
              {both("previous")}
            </button>
            <span className="text-zinc-500">
              {page} / {pages}
            </span>
            <button
              type="button"
              className={subtleButtonClass}
              disabled={page >= pages}
              onClick={() => setPage(page + 1)}
            >
              {both("next")}
            </button>
          </div>
        )}
      </Section>
    </div>
  );
}

function SaleRow({
  sale,
  onVoided,
  onError,
}: {
  sale: AdminSale;
  onVoided: () => void;
  onError: (e: string | null) => void;
}) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const key = useIdempotencyKey();

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await api.voidSale(key.current(), sale.id, reason.trim());
      key.settle();
      setOpen(false);
      onError(null);
      onVoided();
    } catch (err) {
      key.settle(err);
      onError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <tr className="align-top">
      <td className="py-2 pr-3 text-zinc-600">
        {formatDateTime(sale.created_at)}
        {sale.session_code && <span className="block font-mono text-xs">{sale.session_code}</span>}
        {sale.offline && (
          <span className="mt-1 inline-block rounded bg-amber-100 px-1.5 text-xs font-medium text-amber-900" title={sale.synced_at ? `synced ${formatDateTime(sale.synced_at)}` : undefined}>
            {both("offlineTap")} #{sale.device_seq}
          </span>
        )}
      </td>
      <td className="py-2 pr-3">{sale.student_name}</td>
      <td className="py-2 pr-3">{sale.device_label}</td>
      <td className="py-2 pr-3">
        {sale.items.map((i) => (
          <span key={i.menu_item_id} className="block">
            {i.qty} × {i.name}
          </span>
        ))}
      </td>
      <td className="py-2 pr-3 text-right tabular-nums">{formatTzs(sale.total)}</td>
      <td className="py-2">
        <span
          className={`rounded px-1.5 py-0.5 text-xs font-medium ${
            sale.status === "POSTED" ? "bg-emerald-50 text-emerald-800" : "bg-zinc-100 text-zinc-600"
          }`}
        >
          {both(sale.status)}
        </span>
        {sale.status === "VOIDED" && sale.void_reason && (
          <span className="mt-1 block max-w-48 text-xs text-zinc-500">{sale.void_reason}</span>
        )}
        {sale.status === "POSTED" &&
          (open ? (
            <form onSubmit={submit} className="mt-2 flex w-64 flex-col gap-2">
              <input
                className={inputClass}
                placeholder={both("voidReason")}
                aria-label={both("voidReason")}
                value={reason}
                maxLength={300}
                onChange={(e) => setReason(e.target.value)}
                autoFocus
              />
              <div className="flex gap-2">
                <button type="submit" className={buttonClass} disabled={busy || !reason.trim()}>
                  {both("voidSale")}
                </button>
                <button type="button" className={subtleButtonClass} onClick={() => setOpen(false)}>
                  {both("cancel")}
                </button>
              </div>
            </form>
          ) : (
            <button type="button" className={`${subtleButtonClass} mt-2 block`} onClick={() => setOpen(true)}>
              {both("voidSale")}
            </button>
          ))}
      </td>
    </tr>
  );
}
