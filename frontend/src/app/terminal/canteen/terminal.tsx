"use client";

import Link from "next/link";
import { type FormEvent, useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { ApiError } from "@/lib/api";
import { formatTzs } from "@/lib/format";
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
  | { kind: "preview"; uid: string; lookup: Lookup }
  | { kind: "charging"; uid: string; lookup: Lookup }
  | { kind: "paid"; sale: Sale }
  | { kind: "refused"; refusal: Refusal; uid: string | null; lookup: Lookup | null };

function Till({ device }: { device: TerminalDevice }) {
  const online = useOnline();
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

  const lines = useMemo(
    () => (menu?.items ?? []).filter((i) => cart[i.id]).map((item) => ({ item, qty: cart[item.id] })),
    [menu, cart],
  );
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

  async function onCard(uid: string) {
    setStage({ kind: "looking" });
    try {
      const lookup = await terminalApi.lookup(device, uid);
      setStage({ kind: "preview", uid, lookup });
    } catch (e) {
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

  async function charge(uid: string, lookup: Lookup) {
    if (!online || lines.length === 0) return;
    saleId.current ??= newSaleId();
    setStage({ kind: "charging", uid, lookup });
    try {
      const sale = await terminalApi.sell(
        device,
        saleId.current,
        uid,
        lines.map((l) => ({ menu_item_id: l.item.id, qty: l.qty })),
      );
      saleId.current = null;
      setStage({ kind: "paid", sale });
    } catch (e) {
      const refusal = refusalOf(e);
      // Keep the id only if the server may not have seen the request, so a retry can't charge twice.
      if (refusal.code !== "NETWORK") saleId.current = null;
      setStage({ kind: "refused", refusal, uid, lookup });
    }
  }

  return (
    <div className="mx-auto flex w-full max-w-md flex-1 flex-col">
      <header className="sticky top-0 z-10 border-b border-zinc-200 bg-white px-4 py-3">
        <div className="flex items-center justify-between gap-3">
          <div>
            <p className="font-semibold tracking-tight">{menu?.canteen.name ?? both("terminal")}</p>
            <p className="text-xs text-zinc-500">{menu?.device.label}</p>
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

      {!online && (
        <p role="alert" className="bg-amber-100 px-4 py-3 text-sm font-medium text-amber-900">
          <Bi k="offline" />
        </p>
      )}
      {menuError && (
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
          <Paid sale={stage.sale} onNext={reset} />
        ) : (
          <>
            <section aria-label={en("menu")} className="grid grid-cols-2 gap-2">
              {(menu?.items ?? []).map((item) => (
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
                    disabled={busy || !online || lines.length === 0}
                    onClick={() => {
                      if (stage.kind === "preview" || stage.kind === "refused") charge(stage.uid!, stage.lookup!);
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
                    disabled={!nfc || busy || !online || lines.length === 0}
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
                    <button type="submit" className={secondary} disabled={busy || !online || lines.length === 0 || !uidInput.trim()}>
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

function Preview({ lookup, total }: { lookup: Lookup; total: number }) {
  const short = total > lookup.meals_balance;
  return (
    <section className="rounded-lg border border-emerald-200 bg-white p-4">
      <p className="text-xl font-semibold">{lookup.first_name}</p>
      <p className="text-sm text-zinc-600">{lookup.class_name}</p>
      <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
        <dt className="text-zinc-500">{both("meals")}</dt>
        <dd className={`text-right font-semibold tabular-nums ${short ? "text-red-700" : ""}`}>
          {formatTzs(lookup.meals_balance)}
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

function Paid({ sale, onNext }: { sale: Sale; onNext: () => void }) {
  return (
    <section className="flex flex-1 flex-col items-center justify-center gap-4 rounded-lg bg-emerald-700 p-6 text-center text-white">
      <p className="text-4xl font-bold">
        <Bi k="paid" />
      </p>
      <p className="text-2xl font-semibold">{sale.first_name}</p>
      <p className="text-3xl font-bold tabular-nums">{formatTzs(sale.total)}</p>
      <p className="text-sm opacity-90">
        {both("newBalance")}: <strong className="tabular-nums">{formatTzs(sale.meals_balance_after)}</strong>
      </p>
      <button type="button" className="mt-4 rounded-lg bg-white px-6 py-3 font-semibold text-emerald-800" onClick={onNext}>
        {both("nextCustomer")}
      </button>
    </section>
  );
}
