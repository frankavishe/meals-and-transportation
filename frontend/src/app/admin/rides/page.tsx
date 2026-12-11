"use client";

import { type FormEvent, useCallback, useEffect, useState } from "react";
import { ErrorText, L, Section, buttonClass, inputClass, subtleButtonClass } from "@/app/admin/ui";
import { type AdminRide, type Operator, type RidePage, type RideStatus, api } from "@/lib/api";
import { formatDateTime, formatTzs } from "@/lib/format";
import { both } from "@/lib/i18n";
import { errorMessage, useIdempotencyKey } from "@/lib/idempotency";

const PAGE_SIZE = 20;
const STATUSES: RideStatus[] = ["POSTED", "VOIDED"];

export default function AdminRidesPage() {
  const [operators, setOperators] = useState<Operator[]>([]);
  const [operatorId, setOperatorId] = useState("");
  const [day, setDay] = useState("");
  const [status, setStatus] = useState<RideStatus | "">("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<RidePage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const refresh = useCallback(() => setVersion((v) => v + 1), []);

  useEffect(() => {
    let cancelled = false;
    api
      .operators()
      .then((o) => !cancelled && setOperators(o))
      .catch((e) => !cancelled && setError(errorMessage(e)));
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    api
      .rides({
        operator_id: operatorId || undefined,
        date: day || undefined,
        status,
        limit: PAGE_SIZE,
        offset: (page - 1) * PAGE_SIZE,
      })
      .then((d) => !cancelled && (setData(d), setError(null)))
      .catch((e) => !cancelled && setError(errorMessage(e)));
    return () => {
      cancelled = true;
    };
  }, [operatorId, day, status, page, version]);

  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;
  const filter = <T,>(set: (v: T) => void) => (v: T) => {
    set(v);
    setPage(1);
  };

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-semibold tracking-tight">
        <L k="rides" />
      </h1>
      <ErrorText error={error} />
      <Section
        title="rides"
        aside={
          <div className="flex flex-wrap gap-2">
            <select className={inputClass} value={operatorId} onChange={(e) => filter(setOperatorId)(e.target.value)}>
              <option value="">{both("allOperators")}</option>
              {operators.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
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
              onChange={(e) => filter(setStatus)(e.target.value as RideStatus | "")}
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
                  <th className="py-2 pr-3 font-medium">{both("time")}</th>
                  <th className="py-2 pr-3 font-medium">{both("student")}</th>
                  <th className="py-2 pr-3 font-medium">{both("plate")}</th>
                  <th className="py-2 pr-3 font-medium">{both("route")}</th>
                  <th className="py-2 pr-3 font-medium">{both("stagesHeading")}</th>
                  <th className="py-2 pr-3 text-right font-medium">{both("fare")}</th>
                  <th className="py-2 font-medium">{both("status")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-100">
                {data.items.map((r) => (
                  <RideRow key={r.id} ride={r} onVoided={refresh} onError={setError} />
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
            <button type="button" className={subtleButtonClass} disabled={page >= pages} onClick={() => setPage(page + 1)}>
              {both("next")}
            </button>
          </div>
        )}
      </Section>
    </div>
  );
}

function RideRow({
  ride,
  onVoided,
  onError,
}: {
  ride: AdminRide;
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
      await api.voidRide(key.current(), ride.id, reason.trim());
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
        {formatDateTime(ride.created_at)}
        {ride.offline && (
          <span className="mt-1 block w-fit rounded bg-amber-100 px-1.5 text-xs font-medium text-amber-900" title={ride.synced_at ? `synced ${formatDateTime(ride.synced_at)}` : undefined}>
            {both("offlineTap")} #{ride.device_seq}
          </span>
        )}
      </td>
      <td className="py-2 pr-3">{ride.student_name}</td>
      <td className="py-2 pr-3 font-mono">
        {ride.vehicle_plate}
        <span className="block font-sans text-xs text-zinc-500">{ride.operator_name}</span>
      </td>
      <td className="py-2 pr-3">{ride.route_code}</td>
      <td className="py-2 pr-3">
        {ride.boarding_stage}
        {ride.alighting_stage ? ` → ${ride.alighting_stage}` : ""}
        <span className="block text-xs text-zinc-500">{ride.stages}</span>
      </td>
      <td className="py-2 pr-3 text-right tabular-nums">{ride.paid_with === "PASS" ? both("passRide") : formatTzs(ride.fare)}</td>
      <td className="py-2">
        <span
          className={`rounded px-1.5 py-0.5 text-xs font-medium ${
            ride.status === "POSTED" ? "bg-emerald-50 text-emerald-800" : "bg-zinc-100 text-zinc-600"
          }`}
        >
          {both(ride.status)}
        </span>
        {ride.status === "VOIDED" && ride.void_reason && (
          <span className="mt-1 block max-w-48 text-xs text-zinc-500">{ride.void_reason}</span>
        )}
        {ride.status === "POSTED" &&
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
