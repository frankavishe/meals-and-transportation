"use client";

import Link from "next/link";
import { type FormEvent, useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { OfflineStatus } from "@/components/offline-status";
import { ApiError } from "@/lib/api";
import { formatBalance, formatTzs } from "@/lib/format";
import { type Key, both, en, hasLabel, sw } from "@/lib/i18n";
import {
  type DaladalaRoute,
  type Ride,
  type RideLookup,
  type TerminalDevice,
  daladalaApi,
  forgetDevice,
  newSaleId,
  nfcSupported,
  saveDevice,
  saveTerminalChoice,
  scanCardOnce,
  useDevice,
  useOnline,
} from "@/lib/terminal";
import { type Refusal as OfflineRefusal, decideRide, normaliseUid, quote, rideLookup } from "@/lib/offline/decide";
import { enqueue, recordOnline } from "@/lib/offline/store";
import type { DaladalaSnapshot } from "@/lib/offline/types";
import { useOfflineTerminal } from "@/lib/use-offline-terminal";

const ROUTE_REFRESH_MS = 60_000;

const input =
  "rounded-md border border-zinc-300 bg-white px-3 py-2 text-base text-zinc-900 focus:border-emerald-600 focus:outline-none focus:ring-2 focus:ring-emerald-600/20";
const primary =
  "rounded-lg bg-emerald-700 px-4 py-3 text-base font-semibold text-white hover:bg-emerald-800 disabled:cursor-not-allowed disabled:opacity-40";
const secondary =
  "rounded-lg border border-zinc-300 bg-white px-4 py-3 text-base font-medium text-zinc-800 hover:bg-zinc-50 disabled:cursor-not-allowed disabled:opacity-40";

/** A refusal from the API, with the extra fields the terminal shows. */
type Refusal = { code: string; message: string; cap: string | null; remaining: number | null; rideId: string | null };

function refusalOf(e: unknown): Refusal {
  if (e instanceof ApiError) {
    const data = e.data ?? {};
    return {
      code: e.code,
      message: e.message,
      cap: typeof data.cap === "string" ? data.cap : null,
      remaining: typeof data.remaining_today === "number" ? data.remaining_today : null,
      rideId: typeof data.ride_id === "string" ? data.ride_id : null,
    };
  }
  const message = e instanceof Error ? e.message : String(e);
  return { code: "ERROR", message, cap: null, remaining: null, rideId: null };
}

/** A refusal decided on the terminal from its offline data (spec 005). */
function offlineRefusal(r: OfflineRefusal): Refusal {
  return { code: r.code, message: r.code, cap: r.cap ?? null, remaining: r.remainingToday ?? null, rideId: null };
}

const isNetwork = (e: unknown) => e instanceof ApiError && e.code === "NETWORK";

/** What the "paid" screen shows, for a ride charged online or saved offline. */
type Receipt = {
  first_name: string;
  boarding_stage: string;
  alighting_stage: string | null;
  fare: number;
  pass: boolean;
  pass_valid_to: string | null;
  balance_after: number;
  offline: boolean;
};

/** The label for a refusal: transit-specific wording where the shared code is about Meals. */
function refusalKey(refusal: Refusal): Key | null {
  if (refusal.code === "INSUFFICIENT_FUNDS") return "insufficientTransit";
  if (refusal.code === "DAILY_LIMIT_EXCEEDED") return refusal.cap === "SPEND" ? "capSpend" : "capRides";
  return hasLabel(refusal.code) ? refusal.code : null;
}

function Bi({ k }: { k: Key }) {
  return (
    <span className="inline-flex flex-col leading-tight">
      <span>{en(k)}</span>
      <span className="text-sm font-normal opacity-70">{sw(k)}</span>
    </span>
  );
}

function RefusalText({ refusal }: { refusal: Refusal }) {
  const k = refusalKey(refusal);
  return k ? <Bi k={k} /> : <span>{refusal.message}</span>;
}

const noSubscribe = () => () => {};

export default function Terminal() {
  const device = useDevice("daladala");
  if (device === undefined) return <p className="p-6 text-sm text-zinc-500">{both("loading")}</p>;
  if (device === null) return <Setup />;
  return <Fares key={device.id} device={device} />;
}

// ---------------------------------------------------------------- setup

function Setup() {
  const [id, setId] = useState("");
  const [secret, setSecret] = useState("");
  const valid = /^[0-9a-f-]{36}$/i.test(id.trim()) && /^[0-9a-f]{64}$/i.test(secret.trim());

  function submit(e: FormEvent) {
    e.preventDefault();
    if (valid) saveDevice("daladala", { id, secret });
  }

  return (
    <main className="mx-auto flex w-full max-w-md flex-1 flex-col gap-4 p-6">
      <h1 className="text-2xl font-semibold tracking-tight">
        <Bi k="daladalaTerminal" />
      </h1>
      <p className="text-sm text-zinc-600">{both("setupHelp")}</p>
      <form onSubmit={submit} className="flex flex-col gap-3">
        <label className="flex flex-col gap-1 text-sm font-medium text-zinc-700">
          {both("deviceId")}
          <input className={`${input} font-mono text-sm`} value={id} onChange={(e) => setId(e.target.value)} autoComplete="off" />
        </label>
        <label className="flex flex-col gap-1 text-sm font-medium text-zinc-700">
          {both("deviceSecret")}
          <input
            className={`${input} font-mono text-sm`}
            value={secret}
            onChange={(e) => setSecret(e.target.value)}
            type="password"
            autoComplete="off"
          />
        </label>
        <button type="submit" className={primary} disabled={!valid}>
          {both("save")}
        </button>
      </form>
      <SwitchLink />
    </main>
  );
}

function SwitchLink() {
  return (
    <Link href="/terminal" className="text-center text-xs text-zinc-500 underline" onClick={() => saveTerminalChoice(null)}>
      {both("switchTerminal")}
    </Link>
  );
}

// ---------------------------------------------------------------- fares

type Step =
  | { kind: "stages" }
  | { kind: "scanning" }
  | { kind: "looking" }
  | { kind: "preview"; uid: string; lookup: RideLookup; offline: boolean }
  | { kind: "charging"; uid: string; lookup: RideLookup; offline: boolean }
  | { kind: "paid"; receipt: Receipt }
  | { kind: "refused"; refusal: Refusal; uid: string | null; lookup: RideLookup | null };

function Fares({ device }: { device: TerminalDevice }) {
  const online = useOnline();
  const off = useOfflineTerminal<DaladalaSnapshot>("daladala", device);
  const nfc = useSyncExternalStore(noSubscribe, nfcSupported, () => false);
  const [view, setView] = useState<DaladalaRoute | null>(null);
  const [viewError, setViewError] = useState<Refusal | null>(null);
  const [boarding, setBoarding] = useState<number | null>(null);
  const [alighting, setAlighting] = useState<number | null>(null);
  const [step, setStep] = useState<Step>({ kind: "stages" });
  const [uidInput, setUidInput] = useState("");
  // One client_ride_id per confirmed ride, reused when a charge is retried (003 research R4).
  const rideId = useRef<string | null>(null);
  const scan = useRef<AbortController | null>(null);

  const loadRoute = useCallback(() => {
    daladalaApi
      .route(device)
      .then((v) => {
        setView(v);
        setViewError(null);
      })
      .catch((e) => setViewError(refusalOf(e)));
  }, [device]);

  useEffect(() => {
    loadRoute();
    const timer = setInterval(loadRoute, ROUTE_REFRESH_MS);
    return () => clearInterval(timer);
  }, [loadRoute]);

  useEffect(() => () => scan.current?.abort(), []);

  // Offline, the route and fares come from the last offline data.
  const shownView = online && view ? view : (off.snapshot?.data.route ?? view);
  const route = shownView?.route ?? null;
  const canTap = online || !off.stale;
  const flat = route?.fare_kind === "FLAT";
  const ready = boarding !== null && (flat || (alighting !== null && alighting !== boarding));
  const quotedResult = route && ready ? quote(route, boarding!, alighting) : null;
  const quoted = quotedResult?.ok ? quotedResult : null;
  const busy = step.kind === "scanning" || step.kind === "looking" || step.kind === "charging";

  function pick(which: "boarding" | "alighting", seq: number) {
    if (busy || step.kind === "paid") return;
    rideId.current = null; // different stages are a different ride
    if (which === "boarding") {
      setBoarding(seq);
      if (alighting === seq) setAlighting(null);
    } else {
      setAlighting(alighting === seq && flat ? null : seq);
    }
    if (step.kind === "refused" || step.kind === "preview") setStep({ kind: "stages" });
  }

  function reset() {
    scan.current?.abort();
    rideId.current = null;
    setUidInput("");
    setAlighting(null);
    setStep({ kind: "stages" });
    loadRoute();
  }

  function lookupOffline(uid: string) {
    const result = rideLookup(off.snapshot, off.journal, uid, boarding!, alighting, Date.now());
    if (result.ok) setStep({ kind: "preview", uid: result.uid, lookup: result.lookup, offline: true });
    else setStep({ kind: "refused", refusal: offlineRefusal(result), uid: null, lookup: null });
  }

  async function onCard(uid: string) {
    if (!ready) return;
    setStep({ kind: "looking" });
    if (!online) return lookupOffline(uid);
    try {
      const lookup = await daladalaApi.lookup(device, { card_uid: uid, boarding_seq: boarding!, alighting_seq: alighting });
      setStep({ kind: "preview", uid, lookup, offline: false });
    } catch (e) {
      if (isNetwork(e)) return lookupOffline(uid);
      setStep({ kind: "refused", refusal: refusalOf(e), uid: null, lookup: null });
    }
  }

  const stageName = (seq: number | null) => (seq === null ? null : (route?.stages.find((s) => s.seq === seq)?.name ?? String(seq)));

  async function tap() {
    scan.current?.abort();
    const controller = new AbortController();
    scan.current = controller;
    setStep({ kind: "scanning" });
    try {
      await onCard(await scanCardOnce(controller.signal));
    } catch (e) {
      if (controller.signal.aborted) return;
      setStep({ kind: "refused", refusal: refusalOf(e), uid: null, lookup: null });
    }
  }

  /** Decide the ride from the offline data and queue it under the same ride id (FR-006). */
  async function chargeOffline(uid: string, lookup: RideLookup, clientRideId: string) {
    const now = Date.now();
    const decision = decideRide(off.snapshot, off.journal, uid, boarding!, alighting, now);
    if (!decision.ok) {
      setStep({ kind: "refused", refusal: offlineRefusal(decision), uid, lookup });
      return;
    }
    await enqueue({
      client_id: clientRideId,
      kind: "daladala",
      tapped_ms: now,
      snapshot_issued_at: off.snapshot!.data.issued_at,
      card_uid: decision.uid,
      amount: decision.fare,
      meal_qty: 0,
      session_code: null,
      route_id: decision.routeId,
      body: {
        card_uid: decision.uid,
        route_id: decision.routeId,
        boarding_seq: boarding!,
        alighting_seq: alighting,
        fare: decision.fare,
        pass_id: decision.passId,
      },
    });
    rideId.current = null;
    setStep({
      kind: "paid",
      receipt: {
        first_name: lookup.first_name,
        boarding_stage: stageName(boarding)!,
        alighting_stage: stageName(alighting),
        fare: decision.fare,
        pass: decision.passId !== null,
        pass_valid_to: decision.passValidTo,
        balance_after: decision.balanceAfter,
        offline: true,
      },
    });
    if (navigator.onLine) void off.syncNow();
  }

  async function charge(uid: string, lookup: RideLookup, offline: boolean) {
    if (!canTap || !ready) return;
    rideId.current ??= newSaleId();
    const clientRideId = rideId.current;
    setStep({ kind: "charging", uid, lookup, offline });
    if (offline || !online) return chargeOffline(uid, lookup, clientRideId);
    try {
      const ride = await daladalaApi.ride(device, clientRideId, {
        card_uid: uid,
        boarding_seq: boarding!,
        alighting_seq: alighting,
      });
      rideId.current = null;
      await recordOnline({
        client_id: ride.client_ride_id,
        kind: "daladala",
        tapped_ms: Date.now(),
        snapshot_issued_at: null,
        card_uid: normaliseUid(uid) ?? uid,
        amount: ride.fare,
        meal_qty: 0,
        session_code: null,
        route_id: route?.id ?? null,
        body: null,
      }).catch(() => undefined);
      setStep({ kind: "paid", receipt: receiptOf(ride) });
    } catch (e) {
      // No answer: decide offline with the SAME id, so a sync reports "already recorded" if
      // the ride did arrive (spec 005 US1 scenario 5).
      if (isNetwork(e)) return chargeOffline(uid, lookup, clientRideId);
      rideId.current = null;
      setStep({ kind: "refused", refusal: refusalOf(e), uid, lookup });
    }
  }

  return (
    <div className="mx-auto flex w-full max-w-md flex-1 flex-col">
      <header className="sticky top-0 z-10 border-b border-zinc-200 bg-white px-4 py-3">
        <div className="flex items-center justify-between gap-3">
          <div>
            <p className="font-semibold tracking-tight">
              {shownView ? `${shownView.vehicle.plate}${route ? ` · ${route.latra_code}` : ""}` : both("daladalaTerminal")}
            </p>
            <p className="text-xs text-zinc-500">
              {route ? `${route.origin} → ${route.destination}` : shownView?.operator.name}
              {shownView?.conductor ? ` · ${en("conductor")}: ${shownView.conductor.name}` : ""}
            </p>
          </div>
          <span className="rounded-full bg-zinc-100 px-3 py-1 text-xs font-semibold text-zinc-600">{shownView?.device.label}</span>
        </div>
      </header>

      <OfflineStatus
        online={online}
        queuedCount={off.queuedCount}
        refreshedAt={off.snapshot?.fetched_at_local ?? null}
        lastCycle={off.lastCycle}
        syncing={off.syncing}
        stale={off.stale}
        onSync={() => void off.syncNow()}
      />
      {viewError && !(viewError.code === "NETWORK" && off.snapshot) && (
        <div role="alert" className="flex items-center justify-between gap-3 bg-red-50 px-4 py-3 text-sm text-red-800">
          <RefusalText refusal={viewError} />
          {viewError.code === "DEVICE_UNAUTHORISED" ? (
            <button type="button" className="underline" onClick={() => forgetDevice("daladala")}>
              {both("forgetDevice")}
            </button>
          ) : (
            <button type="button" className="underline" onClick={loadRoute}>
              {both("retry")}
            </button>
          )}
        </div>
      )}

      <main className="flex flex-1 flex-col gap-4 p-4">
        {shownView && !route ? (
          <p className="rounded-lg bg-amber-50 p-4 font-medium text-amber-900">
            <Bi k="noRoute" />
          </p>
        ) : step.kind === "paid" ? (
          <Paid receipt={step.receipt} onNext={reset} />
        ) : route ? (
          <>
            <StagePicker
              label="boarding"
              stages={route.stages}
              selected={boarding}
              disabled={busy}
              onPick={(seq) => pick("boarding", seq)}
            />
            <StagePicker
              label="destination"
              stages={route.stages}
              selected={alighting}
              blocked={boarding}
              disabled={busy}
              onPick={(seq) => pick("alighting", seq)}
            />

            <section className="flex items-center justify-between rounded-lg border border-zinc-200 bg-white p-3">
              <span className="font-semibold">{both("fare")}</span>
              {quoted ? (
                <span className="text-right">
                  <span className="block text-xl font-bold tabular-nums">{formatTzs(quoted.fare)}</span>
                  <span className="text-xs text-zinc-500">
                    {en("stagesTravelled")}: {quoted.stages}
                  </span>
                </span>
              ) : (
                <span className="text-sm text-zinc-500">{both("chooseStages")}</span>
              )}
            </section>

            {(step.kind === "preview" || step.kind === "charging" || (step.kind === "refused" && step.lookup)) && (
              <Preview
                lookup={step.kind === "refused" ? step.lookup! : step.lookup}
                offline={step.kind === "refused" ? !online : step.offline}
              />
            )}

            {step.kind === "refused" && (
              <div role="alert" className="rounded-lg bg-red-50 p-4 text-red-800">
                <p className="text-sm font-semibold uppercase tracking-wide">{both("refused")}</p>
                <p className="mt-1 text-lg font-semibold">
                  <RefusalText refusal={step.refusal} />
                </p>
                {step.refusal.code === "DAILY_LIMIT_EXCEEDED" && step.refusal.cap === "SPEND" && step.refusal.remaining !== null && (
                  <p className="mt-1 text-sm">
                    {both("spendLeft")}: <strong className="tabular-nums">{formatTzs(step.refusal.remaining)}</strong>
                  </p>
                )}
              </div>
            )}

            <section className="mt-auto flex flex-col gap-3">
              {step.kind === "preview" || step.kind === "charging" || (step.kind === "refused" && step.uid) ? (
                <div className="grid grid-cols-2 gap-2">
                  <button type="button" className={secondary} disabled={busy} onClick={reset}>
                    {both("cancel")}
                  </button>
                  <button
                    type="button"
                    className={primary}
                    disabled={busy || !canTap || !ready || (step.kind === "refused" && step.refusal.code === "RECENT_TAP")}
                    onClick={() => {
                      if (step.kind === "preview") charge(step.uid, step.lookup, step.offline);
                      else if (step.kind === "refused") charge(step.uid!, step.lookup!, !online);
                    }}
                  >
                    {step.kind === "charging"
                      ? both("loading")
                      : step.kind === "refused"
                        ? both("retry")
                        : `${en("charge")} ${formatTzs(step.lookup.fare)}`}
                  </button>
                </div>
              ) : step.kind === "scanning" ? (
                <div className="flex flex-col items-center gap-3 rounded-lg border-2 border-dashed border-emerald-600 bg-emerald-50 p-6 text-center text-emerald-900">
                  <Bi k="waitingForCard" />
                  <button
                    type="button"
                    className={secondary}
                    onClick={() => {
                      scan.current?.abort();
                      setStep({ kind: "stages" });
                    }}
                  >
                    {both("cancel")}
                  </button>
                </div>
              ) : (
                <>
                  <button type="button" className={primary} disabled={!nfc || busy || !canTap || !ready} onClick={tap}>
                    {step.kind === "looking" ? both("loading") : both("tapCard")}
                  </button>
                  {!nfc && <p className="text-xs text-zinc-500">{both("nfcUnavailable")}</p>}
                  <form
                    className="flex gap-2"
                    onSubmit={(e) => {
                      e.preventDefault();
                      if (uidInput.trim()) onCard(uidInput.trim());
                    }}
                  >
                    <input
                      className={`${input} min-w-0 flex-1 font-mono text-sm`}
                      placeholder={en("cardUid")}
                      aria-label={both("cardUid")}
                      value={uidInput}
                      onChange={(e) => setUidInput(e.target.value)}
                      autoComplete="off"
                    />
                    <button type="submit" className={secondary} disabled={busy || !canTap || !ready || !uidInput.trim()}>
                      {both("simulateTap")}
                    </button>
                  </form>
                </>
              )}
            </section>
          </>
        ) : null}
      </main>

      <footer className="flex justify-center gap-4 px-4 pb-4 text-center">
        <button
          type="button"
          className="text-xs text-zinc-500 underline"
          onClick={() => {
            reset();
            forgetDevice("daladala");
          }}
        >
          {both("forgetDevice")}
        </button>
        <SwitchLink />
      </footer>
    </div>
  );
}

function StagePicker({
  label,
  stages,
  selected,
  blocked = null,
  disabled,
  onPick,
}: {
  label: "boarding" | "destination";
  stages: { seq: number; name: string }[];
  selected: number | null;
  blocked?: number | null;
  disabled: boolean;
  onPick: (seq: number) => void;
}) {
  return (
    <section aria-label={en(label)}>
      <h2 className="mb-2 text-sm font-semibold text-zinc-700">{both(label)}</h2>
      <div className="grid grid-cols-2 gap-2">
        {stages.map((s) => (
          <button
            key={s.seq}
            type="button"
            disabled={disabled || s.seq === blocked}
            onClick={() => onPick(s.seq)}
            aria-pressed={selected === s.seq}
            className={`min-h-12 rounded-lg border px-3 py-2 text-left font-medium disabled:opacity-40 ${
              selected === s.seq ? "border-emerald-700 bg-emerald-700 text-white" : "border-zinc-200 bg-white hover:border-emerald-600"
            }`}
          >
            <span className="mr-1 text-xs opacity-70">{s.seq}.</span>
            {s.name}
          </button>
        ))}
      </div>
    </section>
  );
}

function Preview({ lookup, offline }: { lookup: RideLookup; offline: boolean }) {
  const short = lookup.fare > lookup.transit_balance;
  return (
    <section className="rounded-lg border border-emerald-200 bg-white p-4">
      <p className="flex items-center justify-between text-xl font-semibold">
        <span>{lookup.first_name}</span>
        {offline && (
          <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-900">{both("offlineTap")}</span>
        )}
      </p>
      <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
        <dt className="text-zinc-500">{both("transitBalance")}</dt>
        <dd className={`text-right font-semibold tabular-nums ${short ? "text-red-700" : ""}`}>
          {formatBalance(lookup.transit_balance)}
        </dd>
        <dt className="text-zinc-500">{both("fare")}</dt>
        <dd className="text-right font-semibold tabular-nums">
          {lookup.pass_valid_to ? both("passRide") : formatTzs(lookup.fare)}
        </dd>
        {lookup.pass_valid_to && (
          <>
            <dt className="text-zinc-500">{both("passValidTo")}</dt>
            <dd className="text-right tabular-nums">{lookup.pass_valid_to}</dd>
          </>
        )}
        <dt className="text-zinc-500">{both("ridesToday")}</dt>
        <dd className="text-right tabular-nums">{lookup.rides_today}</dd>
        {lookup.rides_remaining_today !== null && (
          <>
            <dt className="text-zinc-500">{both("ridesLeft")}</dt>
            <dd className="text-right tabular-nums">{lookup.rides_remaining_today}</dd>
          </>
        )}
        {lookup.spend_remaining_today !== null && (
          <>
            <dt className="text-zinc-500">{both("spendLeft")}</dt>
            <dd className="text-right tabular-nums">{formatTzs(lookup.spend_remaining_today)}</dd>
          </>
        )}
      </dl>
      {lookup.recent_tap && (
        <p className="mt-3 rounded-md bg-amber-50 px-3 py-2 text-sm font-medium text-amber-900">
          <Bi k="recentTap" />
        </p>
      )}
    </section>
  );
}

function receiptOf(ride: Ride): Receipt {
  return {
    first_name: ride.first_name,
    boarding_stage: ride.boarding_stage,
    alighting_stage: ride.alighting_stage,
    fare: ride.fare,
    pass: ride.paid_with === "PASS",
    pass_valid_to: ride.pass_valid_to,
    balance_after: ride.transit_balance_after,
    offline: false,
  };
}

function Paid({ receipt, onNext }: { receipt: Receipt; onNext: () => void }) {
  return (
    <section
      className={`flex flex-1 flex-col items-center justify-center gap-4 rounded-lg p-6 text-center text-white ${
        receipt.offline ? "bg-sky-800" : "bg-emerald-700"
      }`}
    >
      <p className="text-4xl font-bold">
        <Bi k={receipt.pass ? "passRide" : receipt.offline ? "paidOffline" : "paid"} />
      </p>
      <p className="text-2xl font-semibold">{receipt.first_name}</p>
      <p className="text-sm opacity-90">
        {receipt.boarding_stage}
        {receipt.alighting_stage ? ` → ${receipt.alighting_stage}` : ""}
      </p>
      <p className="text-3xl font-bold tabular-nums">{formatTzs(receipt.fare)}</p>
      {receipt.pass && receipt.pass_valid_to && (
        <p className="text-sm opacity-90">
          {both("passValidTo")}: <strong>{receipt.pass_valid_to}</strong>
        </p>
      )}
      <p className="text-sm opacity-90">
        {both(receipt.offline ? "expectedBalance" : "newTransitBalance")}:{" "}
        <strong className="tabular-nums">{formatBalance(receipt.balance_after)}</strong>
      </p>
      {receipt.offline && <p className="text-xs opacity-90">{both("offlineSaved")}</p>}
      <button type="button" className="mt-4 rounded-lg bg-white px-6 py-3 font-semibold text-emerald-800" onClick={onNext}>
        {both("nextPassenger")}
      </button>
    </section>
  );
}
