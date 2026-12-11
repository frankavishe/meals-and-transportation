"use client";

import Link from "next/link";
import { type FormEvent, useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { OfflineStatus } from "@/components/offline-status";
import { ApiError } from "@/lib/api";
import { formatBalance, formatTzs } from "@/lib/format";
import { type Key, both, en, hasLabel, sw } from "@/lib/i18n";
import {
  type Lookup,
  type Sale,
  type TerminalDevice,
  type TerminalMenu,
  forgetDevice,
  newSaleId,
  nfcSupported,
  saveDevice,
  saveTerminalChoice,
  scanCardOnce,
  terminalApi,
  useDevice,
  useOnline,
} from "@/lib/terminal";
import { type Refusal as OfflineRefusal, canteenLookup, decideSale, normaliseUid } from "@/lib/offline/decide";
import { enqueue, recordOnline } from "@/lib/offline/store";
import type { CanteenSnapshot } from "@/lib/offline/types";
import { useOfflineTerminal } from "@/lib/use-offline-terminal";

const MENU_REFRESH_MS = 60_000;

const input =
  "rounded-md border border-zinc-300 bg-white px-3 py-2 text-base text-zinc-900 focus:border-emerald-600 focus:outline-none focus:ring-2 focus:ring-emerald-600/20";
const primary =
  "rounded-lg bg-emerald-700 px-4 py-3 text-base font-semibold text-white hover:bg-emerald-800 disabled:cursor-not-allowed disabled:opacity-40";
const secondary =
  "rounded-lg border border-zinc-300 bg-white px-4 py-3 text-base font-medium text-zinc-800 hover:bg-zinc-50 disabled:cursor-not-allowed disabled:opacity-40";

/** A refusal from the API, with the extra fields the terminal shows. */
type Refusal = { code: string; message: string; itemId: string | null; remaining: number | null };

function refusalOf(e: unknown): Refusal {
  if (e instanceof ApiError) {
    const data = e.data ?? {};
    return {
      code: e.code,
      message: e.message,
      itemId: typeof data.menu_item_id === "string" ? data.menu_item_id : null,
      remaining: typeof data.remaining_today === "number" ? data.remaining_today : null,
    };
  }
  return { code: "ERROR", message: e instanceof Error ? e.message : String(e), itemId: null, remaining: null };
}

/** A refusal decided on the terminal from its offline data (spec 005). */
function offlineRefusal(r: OfflineRefusal): Refusal {
  return { code: r.code, message: r.code, itemId: r.menuItemId ?? null, remaining: r.remainingToday ?? null };
}

const isNetwork = (e: unknown) => e instanceof ApiError && e.code === "NETWORK";

/** What the "paid" screen shows, for a sale charged online or saved offline. */
type Receipt = { first_name: string; total: number; balance_after: number; offline: boolean };

function Bi({ k }: { k: Key }) {
  return (
    <span className="inline-flex flex-col leading-tight">
      <span>{en(k)}</span>
      <span className="text-sm font-normal opacity-70">{sw(k)}</span>
    </span>
  );
}

function RefusalText({ refusal }: { refusal: Refusal }) {
  if (!hasLabel(refusal.code)) return <span>{refusal.message}</span>;
  return <Bi k={refusal.code} />;
}

const noSubscribe = () => () => {};

export default function Terminal() {
  const device = useDevice("canteen");
  if (device === undefined) return <p className="p-6 text-sm text-zinc-500">{both("loading")}</p>;
  if (device === null) return <Setup />;
  return <Till key={device.id} device={device} />;
}

// ---------------------------------------------------------------- setup

function Setup() {
  const [id, setId] = useState("");
  const [secret, setSecret] = useState("");
  const valid = /^[0-9a-f-]{36}$/i.test(id.trim()) && /^[0-9a-f]{64}$/i.test(secret.trim());

  function submit(e: FormEvent) {
    e.preventDefault();
    if (valid) saveDevice("canteen", { id, secret });
  }

  return (
    <main className="mx-auto flex w-full max-w-md flex-1 flex-col gap-4 p-6">
      <h1 className="text-2xl font-semibold tracking-tight">
        <Bi k="setupDevice" />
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
    </main>
  );
}

// ---------------------------------------------------------------- till

type Stage =
  | { kind: "cart" }
  | { kind: "scanning" }
  | { kind: "looking" }
  | { kind: "preview"; uid: string; lookup: Lookup; offline: boolean }
  | { kind: "charging"; uid: string; lookup: Lookup; offline: boolean }
  | { kind: "paid"; receipt: Receipt }
  | { kind: "refused"; refusal: Refusal; uid: string | null; lookup: Lookup | null };

function Till({ device }: { device: TerminalDevice }) {
  const online = useOnline();
  const off = useOfflineTerminal<CanteenSnapshot>("canteen", device);
  const nfc = useSyncExternalStore(noSubscribe, nfcSupported, () => false);
  const [menu, setMenu] = useState<TerminalMenu | null>(null);
  const [menuError, setMenuError] = useState<Refusal | null>(null);
  const [cart, setCart] = useState<Record<string, number>>({});
  const [stage, setStage] = useState<Stage>({ kind: "cart" });
  const [uidInput, setUidInput] = useState("");
  // One client_sale_id per confirmed cart, reused when a charge is retried (research R4).
  const saleId = useRef<string | null>(null);
  const scan = useRef<AbortController | null>(null);

  const loadMenu = useCallback(() => {
    terminalApi
      .menu(device)
      .then((m) => {
        setMenu(m);
        setMenuError(null);
      })
      .catch((e) => setMenuError(refusalOf(e)));
  }, [device]);

  useEffect(() => {
    loadMenu();
    const timer = setInterval(loadMenu, MENU_REFRESH_MS);
    return () => clearInterval(timer);
  }, [loadMenu]);

  useEffect(() => () => scan.current?.abort(), []);

  // Offline, the menu comes from the last offline data (prices as at that refresh).
  const shownMenu = online && menu ? menu : (off.snapshot?.data.menu ?? menu);
  const lines = useMemo(
    () => (shownMenu?.items ?? []).filter((i) => cart[i.id]).map((item) => ({ item, qty: cart[item.id] })),
    [shownMenu, cart],
  );
  // Online the server decides; offline the terminal needs fresh offline data (FR-005).
  const canTap = online || !off.stale;
  const total = lines.reduce((sum, l) => sum + l.item.price * l.qty, 0);
  const busy = stage.kind === "scanning" || stage.kind === "looking" || stage.kind === "charging";
  const highlight = stage.kind === "refused" ? stage.refusal.itemId : null;

  function changeCart(id: string, delta: number) {
    if (busy || stage.kind === "paid") return;
    saleId.current = null; // a different cart is a different sale
    setCart((c) => {
      const qty = Math.max(0, Math.min(20, (c[id] ?? 0) + delta));
      const next = { ...c };
      if (qty) next[id] = qty;
      else delete next[id];
      return next;
    });
    if (stage.kind === "refused" || stage.kind === "preview") setStage({ kind: "cart" });
  }

  function reset() {
    scan.current?.abort();
    saleId.current = null;
    setCart({});
    setUidInput("");
    setStage({ kind: "cart" });
    loadMenu();
  }

  function lookupOffline(uid: string) {
    const result = canteenLookup(off.snapshot, off.journal, uid, Date.now());
    if (result.ok) setStage({ kind: "preview", uid: result.uid, lookup: result.lookup, offline: true });
    else setStage({ kind: "refused", refusal: offlineRefusal(result), uid: null, lookup: null });
  }

  async function onCard(uid: string) {
    setStage({ kind: "looking" });
    if (!online) return lookupOffline(uid);
    try {
      const lookup = await terminalApi.lookup(device, uid);
      setStage({ kind: "preview", uid, lookup, offline: false });
    } catch (e) {
      if (isNetwork(e)) return lookupOffline(uid);
      setStage({ kind: "refused", refusal: refusalOf(e), uid: null, lookup: null });
    }
  }

  async function tap() {
    scan.current?.abort();
    const controller = new AbortController();
    scan.current = controller;
    setStage({ kind: "scanning" });
    try {
      await onCard(await scanCardOnce(controller.signal));
    } catch (e) {
      if (controller.signal.aborted) return;
      setStage({ kind: "refused", refusal: refusalOf(e), uid: null, lookup: null });
    }
  }

  function cancelScan() {
    scan.current?.abort();
    setStage({ kind: "cart" });
  }

  /** Decide the sale from the offline data and queue it under the same sale id (FR-006). */
  async function chargeOffline(uid: string, lookup: Lookup, clientSaleId: string) {
    const now = Date.now();
    const cartLines = lines.map((l) => ({ id: l.item.id, qty: l.qty }));
    const decision = decideSale(off.snapshot, off.journal, uid, cartLines, now);
    if (!decision.ok) {
      setStage({ kind: "refused", refusal: offlineRefusal(decision), uid, lookup });
      return;
    }
    await enqueue({
      client_id: clientSaleId,
      kind: "canteen",
      tapped_ms: now,
      snapshot_issued_at: off.snapshot!.data.issued_at,
      card_uid: decision.uid,
      amount: decision.total,
      meal_qty: decision.mealQty,
      session_code: decision.sessionCode,
      route_id: null,
      body: { card_uid: decision.uid, items: decision.lines },
    });
    saleId.current = null;
    setStage({
      kind: "paid",
      receipt: { first_name: lookup.first_name, total: decision.total, balance_after: decision.balanceAfter, offline: true },
    });
    if (navigator.onLine) void off.syncNow();
  }

  async function charge(uid: string, lookup: Lookup, offline: boolean) {
    if (!canTap || lines.length === 0) return;
    saleId.current ??= newSaleId();
    const clientSaleId = saleId.current;
    setStage({ kind: "charging", uid, lookup, offline });
    if (offline || !online) return chargeOffline(uid, lookup, clientSaleId);
    try {
      const sale = await terminalApi.sell(
        device,
        clientSaleId,
        uid,
        lines.map((l) => ({ menu_item_id: l.item.id, qty: l.qty })),
      );
      saleId.current = null;
      await recordOnline({
        client_id: sale.client_sale_id,
        kind: "canteen",
        tapped_ms: Date.now(),
        snapshot_issued_at: null,
        card_uid: normaliseUid(uid) ?? uid,
        amount: sale.total,
        meal_qty: sale.items.filter((i) => i.is_meal).reduce((n, i) => n + i.qty, 0),
        session_code: sale.session_code,
        route_id: null,
        body: null,
      }).catch(() => undefined);
      setStage({ kind: "paid", receipt: receiptOf(sale) });
    } catch (e) {
      // No answer: the server may or may not have it. Decide offline with the SAME id, so the
      // sync answers "already recorded" if it did arrive (spec 005 US1 scenario 5).
      if (isNetwork(e)) return chargeOffline(uid, lookup, clientSaleId);
      saleId.current = null;
      setStage({ kind: "refused", refusal: refusalOf(e), uid, lookup });
    }
  }

  return (
    <div className="mx-auto flex w-full max-w-md flex-1 flex-col">
      <header className="sticky top-0 z-10 border-b border-zinc-200 bg-white px-4 py-3">
        <div className="flex items-center justify-between gap-3">
          <div>
            <p className="font-semibold tracking-tight">{shownMenu?.canteen.name ?? both("terminal")}</p>
            <p className="text-xs text-zinc-500">{shownMenu?.device.label}</p>
          </div>
          <span
            className={`rounded-full px-3 py-1 text-xs font-semibold ${
              menu?.current_session ? "bg-emerald-100 text-emerald-800" : "bg-zinc-100 text-zinc-600"
            }`}
          >
            {menu?.current_session
              ? `${menu.current_session.code} ${menu.current_session.start_time}–${menu.current_session.end_time}`
              : both("noSession")}
          </span>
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
      {menuError && !(menuError.code === "NETWORK" && off.snapshot) && (
        <div role="alert" className="flex items-center justify-between gap-3 bg-red-50 px-4 py-3 text-sm text-red-800">
          <RefusalText refusal={menuError} />
          {menuError.code === "DEVICE_UNAUTHORISED" ? (
            <button type="button" className="underline" onClick={() => forgetDevice("canteen")}>
              {both("forgetDevice")}
            </button>
          ) : (
            <button type="button" className="underline" onClick={loadMenu}>
              {both("retry")}
            </button>
          )}
        </div>
      )}

      <main className="flex flex-1 flex-col gap-4 p-4">
        {stage.kind === "paid" ? (
          <Paid receipt={stage.receipt} onNext={reset} />
        ) : (
          <>
            <section aria-label={en("menu")} className="grid grid-cols-2 gap-2">
              {(shownMenu?.items ?? []).map((item) => (
                <button
                  key={item.id}
                  type="button"
                  disabled={busy}
                  onClick={() => changeCart(item.id, 1)}
                  className={`flex min-h-20 flex-col items-start justify-between rounded-lg border bg-white p-3 text-left hover:border-emerald-600 disabled:opacity-50 ${
                    highlight === item.id ? "border-red-500 ring-2 ring-red-500/30" : "border-zinc-200"
                  }`}
                >
                  <span className="font-medium">{item.name}</span>
                  <span className="flex w-full items-center justify-between text-sm text-zinc-600">
                    <span className="tabular-nums">{formatTzs(item.price)}</span>
                    {item.is_meal && (
                      <span className="rounded bg-emerald-50 px-1.5 text-xs font-medium text-emerald-800">{both("meal")}</span>
                    )}
                  </span>
                </button>
              ))}
            </section>

            <section className="rounded-lg border border-zinc-200 bg-white p-3">
              <div className="mb-2 flex items-center justify-between">
                <h2 className="font-semibold">{both("cart")}</h2>
                {lines.length > 0 && (
                  <button type="button" className="text-sm text-zinc-600 underline" disabled={busy} onClick={reset}>
                    {both("clear")}
                  </button>
                )}
              </div>
              {lines.length === 0 ? (
                <p className="text-sm text-zinc-500">{both("emptyCart")}</p>
              ) : (
                <ul className="divide-y divide-zinc-100">
                  {lines.map(({ item, qty }) => (
                    <li
                      key={item.id}
                      className={`flex items-center justify-between gap-2 py-2 ${highlight === item.id ? "text-red-700" : ""}`}
                    >
                      <span className="flex-1">{item.name}</span>
                      <span className="flex items-center gap-2">
                        <button
                          type="button"
                          aria-label="−"
                          className="h-8 w-8 rounded border border-zinc-300"
                          disabled={busy}
                          onClick={() => changeCart(item.id, -1)}
                        >
                          −
                        </button>
                        <span className="w-6 text-center tabular-nums">{qty}</span>
                        <button
                          type="button"
                          aria-label="+"
                          className="h-8 w-8 rounded border border-zinc-300"
                          disabled={busy}
                          onClick={() => changeCart(item.id, 1)}
                        >
                          +
                        </button>
                      </span>
                      <span className="w-24 text-right tabular-nums">{formatTzs(item.price * qty)}</span>
                    </li>
                  ))}
                </ul>
              )}
              <p className="mt-2 flex justify-between border-t border-zinc-200 pt-2 font-semibold">
                <span>{both("total")}</span>
                <span className="tabular-nums">{formatTzs(total)}</span>
              </p>
            </section>

            {(stage.kind === "preview" || stage.kind === "charging" || (stage.kind === "refused" && stage.lookup)) && (
              <Preview
                lookup={stage.kind === "refused" ? stage.lookup! : stage.lookup}
                total={total}
                offline={stage.kind === "refused" ? !online : stage.offline}
              />
            )}

            {stage.kind === "refused" && (
              <div role="alert" className="rounded-lg bg-red-50 p-4 text-red-800">
                <p className="text-sm font-semibold uppercase tracking-wide">{both("refused")}</p>
                <p className="mt-1 text-lg font-semibold">
                  <RefusalText refusal={stage.refusal} />
                </p>
                {stage.refusal.code === "DAILY_LIMIT_EXCEEDED" && stage.refusal.remaining !== null && (
                  <p className="mt-1 text-sm">
                    {both("remainingToday")}: <strong className="tabular-nums">{formatTzs(stage.refusal.remaining)}</strong>
                  </p>
                )}
              </div>
            )}

            <section className="mt-auto flex flex-col gap-3">
              {stage.kind === "preview" || stage.kind === "charging" || (stage.kind === "refused" && stage.uid) ? (
                <div className="grid grid-cols-2 gap-2">
                  <button type="button" className={secondary} disabled={busy} onClick={reset}>
                    {both("cancel")}
                  </button>
                  <button
                    type="button"
                    className={primary}
                    disabled={busy || !canTap || lines.length === 0}
                    onClick={() => {
                      if (stage.kind === "preview") charge(stage.uid, stage.lookup, stage.offline);
                      else if (stage.kind === "refused") charge(stage.uid!, stage.lookup!, !online);
                    }}
                  >
                    {stage.kind === "charging"
                      ? both("loading")
                      : stage.kind === "refused"
                        ? both("retry")
                        : `${en("charge")} ${formatTzs(total)}`}
                  </button>
                </div>
              ) : stage.kind === "scanning" ? (
                <div className="flex flex-col items-center gap-3 rounded-lg border-2 border-dashed border-emerald-600 bg-emerald-50 p-6 text-center text-emerald-900">
                  <Bi k="waitingForCard" />
                  <button type="button" className={secondary} onClick={cancelScan}>
                    {both("cancel")}
                  </button>
                </div>
              ) : (
                <>
                  <button
                    type="button"
                    className={primary}
                    disabled={!nfc || busy || !canTap || lines.length === 0}
                    onClick={tap}
                  >
                    {stage.kind === "looking" ? both("loading") : both("tapCard")}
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
                    <button type="submit" className={secondary} disabled={busy || !canTap || lines.length === 0 || !uidInput.trim()}>
                      {both("simulateTap")}
                    </button>
                  </form>
                </>
              )}
            </section>
          </>
        )}
      </main>

      <footer className="flex justify-center gap-4 px-4 pb-4 text-center">
        <button
          type="button"
          className="text-xs text-zinc-500 underline"
          onClick={() => {
            reset();
            forgetDevice("canteen");
          }}
        >
          {both("forgetDevice")}
        </button>
        <Link href="/terminal" className="text-xs text-zinc-500 underline" onClick={() => saveTerminalChoice(null)}>
          {both("switchTerminal")}
        </Link>
      </footer>
    </div>
  );
}

function Preview({ lookup, total, offline }: { lookup: Lookup; total: number; offline: boolean }) {
  const short = total > lookup.meals_balance;
  return (
    <section className="rounded-lg border border-emerald-200 bg-white p-4">
      <p className="flex items-center justify-between text-xl font-semibold">
        <span>{lookup.first_name}</span>
        {offline && (
          <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-900">{both("offlineTap")}</span>
        )}
      </p>
      <p className="text-sm text-zinc-600">{lookup.class_name}</p>
      <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
        <dt className="text-zinc-500">{both("meals")}</dt>
        <dd className={`text-right font-semibold tabular-nums ${short ? "text-red-700" : ""}`}>
          {formatBalance(lookup.meals_balance)}
        </dd>
        <dt className="text-zinc-500">{both("spentToday")}</dt>
        <dd className="text-right tabular-nums">{formatTzs(lookup.spent_today)}</dd>
        <dt className="text-zinc-500">{both("remainingToday")}</dt>
        <dd className="text-right tabular-nums">
          {lookup.remaining_today === null ? both("noLimit") : formatTzs(lookup.remaining_today)}
        </dd>
      </dl>
      {lookup.meal_taken_this_session && (
        <p className="mt-3 rounded-md bg-amber-50 px-3 py-2 text-sm font-medium text-amber-900">
          <Bi k="mealTaken" />
        </p>
      )}
    </section>
  );
}

function receiptOf(sale: Sale): Receipt {
  return { first_name: sale.first_name, total: sale.total, balance_after: sale.meals_balance_after, offline: false };
}

function Paid({ receipt, onNext }: { receipt: Receipt; onNext: () => void }) {
  return (
    <section
      className={`flex flex-1 flex-col items-center justify-center gap-4 rounded-lg p-6 text-center text-white ${
        receipt.offline ? "bg-sky-800" : "bg-emerald-700"
      }`}
    >
      <p className="text-4xl font-bold">
        <Bi k={receipt.offline ? "paidOffline" : "paid"} />
      </p>
      <p className="text-2xl font-semibold">{receipt.first_name}</p>
      <p className="text-3xl font-bold tabular-nums">{formatTzs(receipt.total)}</p>
      <p className="text-sm opacity-90">
        {both(receipt.offline ? "expectedBalance" : "newBalance")}:{" "}
        <strong className="tabular-nums">{formatBalance(receipt.balance_after)}</strong>
      </p>
      {receipt.offline && <p className="text-xs opacity-90">{both("offlineSaved")}</p>}
      <button type="button" className="mt-4 rounded-lg bg-white px-6 py-3 font-semibold text-emerald-800" onClick={onNext}>
        {both("nextCustomer")}
      </button>
    </section>
  );
}
