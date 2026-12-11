"use client";

import { useEffect, useState } from "react";
import { Field, L, Section, buttonClass, inputClass, subtleButtonClass } from "@/app/admin/ui";
import { type TransitCaps, type TransitOverview, guardianApi } from "@/lib/api";
import { formatBalance, formatDateTime, formatTzs } from "@/lib/format";
import { both } from "@/lib/i18n";
import { useIdempotencyKey } from "@/lib/idempotency";

type Props = {
  token: string;
  studentId: string;
  version: number;
  onChange: () => void;
  onError: (e: unknown) => void;
};

/** Transit balance, daily caps, weekly passes and recent daladala rides (spec 004, US4). */
export default function TransportSection({ token, studentId, version, onChange, onError }: Props) {
  const [data, setData] = useState<TransitOverview | null>(null);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let cancelled = false;
    guardianApi
      .transit(token, studentId)
      .then((d) => !cancelled && setData(d))
      .catch((e) => !cancelled && onError(e));
    return () => {
      cancelled = true;
    };
  }, [token, studentId, version, reload, onError]);

  if (!data) return null;
  const changed = () => {
    setReload((r) => r + 1);
    onChange();
  };
  return (
    <Section title="transport">
      <dl className="grid max-w-sm grid-cols-2 gap-y-1 text-sm">
        <dt className="text-zinc-500">{both("transitBalance")}</dt>
        <dd className="text-right font-semibold tabular-nums">{formatBalance(data.transit_balance)}</dd>
        <dt className="text-zinc-500">{both("today")}</dt>
        <dd className="text-right tabular-nums">
          {data.today.rides} · {formatTzs(data.today.spent)}
        </dd>
      </dl>
      <CapsForm
        key={`${data.caps.daily_ride_cap}-${data.caps.daily_spend_cap}`}
        token={token}
        studentId={studentId}
        caps={data.caps}
        onSaved={changed}
        onError={onError}
      />
      <Passes token={token} studentId={studentId} data={data} onBought={changed} onError={onError} />
      <RecentRides rides={data.recent_rides} />
    </Section>
  );
}

function digits(value: string): number | null {
  const n = Number(value.trim());
  return value.trim() && Number.isInteger(n) && n > 0 ? n : null;
}

function CapsForm({
  token,
  studentId,
  caps,
  onSaved,
  onError,
}: {
  token: string;
  studentId: string;
  caps: TransitCaps;
  onSaved: () => void;
  onError: (e: unknown) => void;
}) {
  const [rides, setRides] = useState(caps.daily_ride_cap?.toString() ?? "");
  const [spend, setSpend] = useState(caps.daily_spend_cap?.toString() ?? "");
  const [busy, setBusy] = useState(false);

  async function save(next: TransitCaps) {
    setBusy(true);
    try {
      await guardianApi.setTransitCaps(token, studentId, next);
      onSaved();
    } catch (e) {
      onError(e);
    } finally {
      setBusy(false);
    }
  }

  const rideValue = rides.trim() ? digits(rides) : null;
  const spendValue = spend.trim() ? digits(spend) : null;
  const invalid = (rides.trim() !== "" && rideValue === null) || (spend.trim() !== "" && spendValue === null);

  return (
    <div className="mt-6 flex flex-col gap-3 border-t border-zinc-100 pt-5">
      <p className="text-xs text-zinc-500">{both("capsHelp")}</p>
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (!invalid) save({ daily_ride_cap: rideValue, daily_spend_cap: spendValue });
        }}
      >
        <Field label="dailyRideCap">
          <input className={`${inputClass} w-32`} inputMode="numeric" value={rides} onChange={(e) => setRides(e.target.value)} placeholder={both("noLimit")} />
        </Field>
        <Field label="dailySpendCap">
          <input className={`${inputClass} w-44`} inputMode="numeric" value={spend} onChange={(e) => setSpend(e.target.value)} placeholder={both("noLimit")} />
        </Field>
        <button className={buttonClass} disabled={busy || invalid}>
          {both("save")}
        </button>
        {(caps.daily_ride_cap !== null || caps.daily_spend_cap !== null) && (
          <button
            type="button"
            className={subtleButtonClass}
            disabled={busy}
            onClick={() => save({ daily_ride_cap: null, daily_spend_cap: null })}
          >
            {both("clearLimit")}
          </button>
        )}
      </form>
    </div>
  );
}

function Passes({
  token,
  studentId,
  data,
  onBought,
  onError,
}: {
  token: string;
  studentId: string;
  data: TransitOverview;
  onBought: () => void;
  onError: (e: unknown) => void;
}) {
  const [routeId, setRouteId] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  // One key per confirmed purchase, kept across a network retry.
  const key = useIdempotencyKey();
  const route = data.pass_routes.find((r) => r.id === routeId) ?? null;

  async function buy() {
    if (!route) return;
    setBusy(true);
    try {
      await guardianApi.buyPass(token, key.current(), studentId, route.id);
      key.settle();
      setConfirming(false);
      setRouteId("");
      onBought();
    } catch (e) {
      key.settle(e);
      onError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mt-6 flex flex-col gap-3 border-t border-zinc-100 pt-5">
      <p className="text-sm font-medium text-zinc-700">
        <L k="passes" />
      </p>
      {data.passes.length > 0 && (
        <ul className="divide-y divide-zinc-100 text-sm">
          {data.passes.map((p) => (
            <li key={p.id} className="flex flex-wrap justify-between gap-2 py-2">
              <span>
                <strong>{p.route_code}</strong> · {p.operator_name}
              </span>
              <span className="tabular-nums text-zinc-600">
                {p.valid_from} – {p.valid_to} · {formatTzs(p.price)}{" "}
                <span className={p.active ? "font-medium text-emerald-700" : "text-zinc-400"}>
                  {both(p.active ? "active" : "expired")}
                </span>
              </span>
            </li>
          ))}
        </ul>
      )}
      {data.pass_routes.length === 0 ? (
        <p className="text-sm text-zinc-500">{both("noPassRoutes")}</p>
      ) : (
        <div className="flex flex-wrap items-end gap-2">
          <Field label="choosePassRoute">
            <select
              className={inputClass}
              value={routeId}
              disabled={busy}
              onChange={(e) => {
                setRouteId(e.target.value);
                setConfirming(false);
              }}
            >
              <option value="">—</option>
              {data.pass_routes.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.latra_code} · {r.origin} → {r.destination} · {formatTzs(r.pass_price)}
                </option>
              ))}
            </select>
          </Field>
          <button type="button" className={buttonClass} disabled={!route || busy} onClick={() => setConfirming(true)}>
            {both("buyPass")}
          </button>
        </div>
      )}
      {confirming && route && (
        <div role="dialog" aria-modal="false" className="rounded-md border-2 border-amber-400 bg-amber-50 p-4 text-sm">
          <p className="font-semibold">
            {route.latra_code} · {route.operator_name} · {formatTzs(route.pass_price)}
          </p>
          <p className="mt-1 text-amber-900">{both("passConfirm")}</p>
          <div className="mt-3 flex gap-2">
            <button type="button" className={buttonClass} disabled={busy} onClick={buy}>
              {busy ? both("loading") : both("confirmBuy")}
            </button>
            <button type="button" className={subtleButtonClass} disabled={busy} onClick={() => setConfirming(false)}>
              {both("cancel")}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

function RecentRides({ rides }: { rides: TransitOverview["recent_rides"] }) {
  return (
    <div className="mt-6 flex flex-col gap-2 border-t border-zinc-100 pt-5">
      <p className="text-sm font-medium text-zinc-700">
        <L k="recentRides" />
      </p>
      {rides.length === 0 ? (
        <p className="text-sm text-zinc-500">{both("empty")}</p>
      ) : (
        <ul className="divide-y divide-zinc-100 text-sm">
          {rides.map((r, i) => (
            <li key={`${r.created_at}-${i}`} className="flex flex-wrap justify-between gap-2 py-2">
              <span>
                <span className="text-zinc-500">{formatDateTime(r.created_at)}</span> · <strong>{r.route_code}</strong>{" "}
                {r.boarding_stage}
                {r.alighting_stage ? ` → ${r.alighting_stage}` : ""}
              </span>
              <span className={`tabular-nums ${r.status === "VOIDED" ? "text-zinc-400 line-through" : ""}`}>
                {r.paid_with === "PASS" ? both("passRide") : formatTzs(r.fare)}
                {r.status === "VOIDED" && <span className="ml-2 no-underline">{both("VOIDED")}</span>}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
