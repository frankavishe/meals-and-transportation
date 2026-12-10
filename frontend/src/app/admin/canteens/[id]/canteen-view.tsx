"use client";

import Link from "next/link";
import { type FormEvent, use, useCallback, useEffect, useState } from "react";
import { ErrorText, Field, Section, buttonClass, inputClass, subtleButtonClass } from "@/app/admin/ui";
import {
  ALLERGENS,
  type Allergen,
  type CanteenDetail,
  type Device,
  type MealSession,
  type MenuItem,
  api,
} from "@/lib/api";
import { formatDateTime, formatTzs } from "@/lib/format";
import { both } from "@/lib/i18n";
import { errorMessage } from "@/lib/idempotency";

type Props = { canteenId: string; onChange: () => void; onError: (e: string | null) => void };

export default function CanteenView({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [canteen, setCanteen] = useState<CanteenDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const refresh = useCallback(() => setVersion((v) => v + 1), []);

  useEffect(() => {
    let cancelled = false;
    api
      .canteen(id)
      .then((c) => !cancelled && (setCanteen(c), setError(null)))
      .catch((e) => !cancelled && setError(errorMessage(e)));
    return () => {
      cancelled = true;
    };
  }, [id, version]);

  if (!canteen) {
    return error ? <ErrorText error={error} /> : <p className="text-sm text-zinc-500">{both("loading")}</p>;
  }

  const props = { canteenId: canteen.id, onChange: refresh, onError: setError };
  return (
    <div className="flex flex-col gap-6">
      <div>
        <Link href="/admin/canteens" className="text-sm text-emerald-700 hover:underline">
          ← {both("canteens")}
        </Link>
        <h1 className="mt-2 text-2xl font-semibold tracking-tight">{canteen.name}</h1>
      </div>
      <ErrorText error={error} />
      <Sessions sessions={canteen.sessions} {...props} />
      <Items items={canteen.items} {...props} />
      <Devices devices={canteen.devices} {...props} />
    </div>
  );
}

/** Run an admin call, report its error, and refresh on success. */
function useAction({ onChange, onError }: Pick<Props, "onChange" | "onError">) {
  const [busy, setBusy] = useState(false);
  const run = async (action: () => Promise<unknown>): Promise<boolean> => {
    setBusy(true);
    try {
      await action();
      onError(null);
      onChange();
      return true;
    } catch (e) {
      onError(errorMessage(e));
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { busy, run };
}

// ---------------------------------------------------------------- sessions

function Sessions({ sessions, canteenId, ...props }: Props & { sessions: MealSession[] }) {
  const { busy, run } = useAction(props);
  const [code, setCode] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");

  async function add(e: FormEvent) {
    e.preventDefault();
    const ok = await run(() => api.createSession(canteenId, { code, start_time: start, end_time: end }));
    if (ok) {
      setCode("");
      setStart("");
      setEnd("");
    }
  }

  return (
    <Section title="sessions">
      {sessions.length === 0 ? (
        <p className="text-sm text-zinc-500">{both("empty")}</p>
      ) : (
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-zinc-500">
            <tr>
              <th className="py-2 pr-3 font-medium">{both("session")}</th>
              <th className="py-2 pr-3 font-medium">{both("startTime")}</th>
              <th className="py-2 pr-3 font-medium">{both("endTime")}</th>
              <th />
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-100">
            {sessions.map((s) => (
              <SessionRow key={`${s.id}-${s.start_time}-${s.end_time}`} session={s} busy={busy} run={run} />
            ))}
          </tbody>
        </table>
      )}
      <form onSubmit={add} className="mt-4 grid grid-cols-[1fr_auto_auto_auto] items-end gap-2">
        <Field label="sessionCode">
          <input
            className={inputClass}
            value={code}
            onChange={(e) => setCode(e.target.value.toUpperCase().replace(/[^A-Z_]/g, ""))}
            maxLength={20}
          />
        </Field>
        <Field label="startTime">
          <input type="time" className={inputClass} value={start} onChange={(e) => setStart(e.target.value)} />
        </Field>
        <Field label="endTime">
          <input type="time" className={inputClass} value={end} onChange={(e) => setEnd(e.target.value)} />
        </Field>
        <button type="submit" className={buttonClass} disabled={busy || code.length < 2 || !start || !end}>
          {both("add")}
        </button>
      </form>
    </Section>
  );
}

function SessionRow({
  session,
  busy,
  run,
}: {
  session: MealSession;
  busy: boolean;
  run: (action: () => Promise<unknown>) => Promise<boolean>;
}) {
  const [editing, setEditing] = useState(false);
  const [start, setStart] = useState(session.start_time);
  const [end, setEnd] = useState(session.end_time);

  return (
    <tr>
      <td className="py-2 pr-3 font-mono">{session.code}</td>
      {editing ? (
        <>
          <td className="py-2 pr-3">
            <input type="time" className={inputClass} value={start} onChange={(e) => setStart(e.target.value)} />
          </td>
          <td className="py-2 pr-3">
            <input type="time" className={inputClass} value={end} onChange={(e) => setEnd(e.target.value)} />
          </td>
          <td className="flex justify-end gap-2 py-2">
            <button
              type="button"
              className={subtleButtonClass}
              disabled={busy}
              onClick={async () => {
                if (await run(() => api.updateSession(session.id, { start_time: start, end_time: end }))) setEditing(false);
              }}
            >
              {both("save")}
            </button>
            <button type="button" className={subtleButtonClass} onClick={() => setEditing(false)}>
              {both("cancel")}
            </button>
          </td>
        </>
      ) : (
        <>
          <td className="py-2 pr-3 tabular-nums">{session.start_time}</td>
          <td className="py-2 pr-3 tabular-nums">{session.end_time}</td>
          <td className="flex justify-end gap-2 py-2">
            <button type="button" className={subtleButtonClass} disabled={busy} onClick={() => setEditing(true)}>
              {both("edit")}
            </button>
            <button
              type="button"
              className={subtleButtonClass}
              disabled={busy}
              onClick={() => run(() => api.deleteSession(session.id))}
            >
              {both("delete")}
            </button>
          </td>
        </>
      )}
    </tr>
  );
}

// ---------------------------------------------------------------- menu

function AllergenChecks({ value, onChange }: { value: Allergen[]; onChange: (v: Allergen[]) => void }) {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1">
      {ALLERGENS.map((a) => (
        <label key={a} className="flex items-center gap-1.5 text-sm">
          <input
            type="checkbox"
            checked={value.includes(a)}
            onChange={(e) => onChange(e.target.checked ? [...value, a] : value.filter((x) => x !== a))}
          />
          {both(a)}
        </label>
      ))}
    </div>
  );
}

function ItemForm({
  initial,
  submitLabel,
  busy,
  onSubmit,
  onCancel,
}: {
  initial: { name: string; price: string; is_meal: boolean; allergens: Allergen[] };
  submitLabel: "addItem" | "save";
  busy: boolean;
  onSubmit: (v: { name: string; price: number; is_meal: boolean; allergens: Allergen[] }) => Promise<boolean>;
  onCancel?: () => void;
}) {
  const [name, setName] = useState(initial.name);
  const [price, setPrice] = useState(initial.price);
  const [isMeal, setIsMeal] = useState(initial.is_meal);
  const [allergens, setAllergens] = useState<Allergen[]>(initial.allergens);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const ok = await onSubmit({ name: name.trim(), price: Number(price), is_meal: isMeal, allergens });
    if (ok && submitLabel === "addItem") {
      setName("");
      setPrice("");
      setIsMeal(false);
      setAllergens([]);
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-3 rounded-md bg-zinc-50 p-3">
      <div className="grid grid-cols-[1fr_10rem] gap-2">
        <Field label="name">
          <input className={inputClass} value={name} onChange={(e) => setName(e.target.value)} maxLength={100} />
        </Field>
        <Field label="price">
          <input
            className={inputClass}
            inputMode="numeric"
            value={price}
            onChange={(e) => setPrice(e.target.value.replace(/\D/g, ""))}
          />
        </Field>
      </div>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={isMeal} onChange={(e) => setIsMeal(e.target.checked)} />
        {both("isMeal")}
      </label>
      <div className="text-sm">
        <p className="mb-1 font-medium text-zinc-700">{both("allergens")}</p>
        <AllergenChecks value={allergens} onChange={setAllergens} />
      </div>
      <div className="flex gap-2">
        <button type="submit" className={buttonClass} disabled={busy || !name.trim() || !price || Number(price) <= 0}>
          {both(submitLabel)}
        </button>
        {onCancel && (
          <button type="button" className={subtleButtonClass} onClick={onCancel}>
            {both("cancel")}
          </button>
        )}
      </div>
    </form>
  );
}

function Items({ items, canteenId, ...props }: Props & { items: MenuItem[] }) {
  const { busy, run } = useAction(props);
  const [editing, setEditing] = useState<string | null>(null);

  return (
    <Section title="menuItems">
      {items.length === 0 ? (
        <p className="text-sm text-zinc-500">{both("empty")}</p>
      ) : (
        <ul className="mb-4 divide-y divide-zinc-100">
          {items.map((item) =>
            editing === item.id ? (
              <li key={item.id} className="py-2">
                <ItemForm
                  initial={{ ...item, price: String(item.price) }}
                  submitLabel="save"
                  busy={busy}
                  onCancel={() => setEditing(null)}
                  onSubmit={async (v) => {
                    const ok = await run(() => api.updateItem(item.id, v));
                    if (ok) setEditing(null);
                    return ok;
                  }}
                />
              </li>
            ) : (
              <li key={item.id} className={`flex items-center justify-between gap-3 py-2 ${item.active ? "" : "opacity-60"}`}>
                <div>
                  <p className="font-medium">
                    {item.name}
                    {item.is_meal && (
                      <span className="ml-2 rounded bg-emerald-50 px-1.5 text-xs font-medium text-emerald-800">
                        {both("meal")}
                      </span>
                    )}
                    {!item.active && (
                      <span className="ml-2 rounded bg-zinc-100 px-1.5 text-xs text-zinc-600">{both("inactive")}</span>
                    )}
                  </p>
                  <p className="text-xs text-zinc-500">
                    {formatTzs(item.price)}
                    {item.allergens.length > 0 && <> · {item.allergens.map((a) => both(a)).join(", ")}</>}
                  </p>
                </div>
                <div className="flex gap-2">
                  <button type="button" className={subtleButtonClass} disabled={busy} onClick={() => setEditing(item.id)}>
                    {both("edit")}
                  </button>
                  <button
                    type="button"
                    className={subtleButtonClass}
                    disabled={busy}
                    onClick={() => run(() => api.updateItem(item.id, { active: !item.active }))}
                  >
                    {both(item.active ? "deactivate" : "activate")}
                  </button>
                </div>
              </li>
            ),
          )}
        </ul>
      )}
      <ItemForm
        initial={{ name: "", price: "", is_meal: false, allergens: [] }}
        submitLabel="addItem"
        busy={busy}
        onSubmit={(v) => run(() => api.createItem(canteenId, v))}
      />
    </Section>
  );
}

// ---------------------------------------------------------------- devices

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      className={subtleButtonClass}
      onClick={async () => {
        await navigator.clipboard.writeText(text);
        setCopied(true);
      }}
    >
      {both(copied ? "copied" : "copy")}
    </button>
  );
}

function Devices({ devices, canteenId, ...props }: Props & { devices: Device[] }) {
  const { busy, run } = useAction(props);
  const [label, setLabel] = useState("");
  const [registered, setRegistered] = useState<{ device: Device; secret: string } | null>(null);

  async function register(e: FormEvent) {
    e.preventDefault();
    const ok = await run(async () => setRegistered(await api.registerDevice(canteenId, label.trim())));
    if (ok) setLabel("");
  }

  return (
    <Section
      title="devices"
      aside={
        <Link href="/terminal/canteen" className="text-sm text-emerald-700 hover:underline" target="_blank">
          {both("openTerminal")} ↗
        </Link>
      }
    >
      {registered && (
        <div role="dialog" aria-modal="false" className="mb-4 rounded-md border-2 border-amber-400 bg-amber-50 p-4">
          <p className="mb-3 text-sm font-semibold text-amber-900">{both("secretOnce")}</p>
          <dl className="flex flex-col gap-2 text-sm">
            <div>
              <dt className="text-xs text-zinc-600">{both("deviceId")}</dt>
              <dd className="flex items-center gap-2">
                <code className="break-all rounded bg-white px-2 py-1">{registered.device.id}</code>
                <CopyButton text={registered.device.id} />
              </dd>
            </div>
            <div>
              <dt className="text-xs text-zinc-600">{both("deviceSecret")}</dt>
              <dd className="flex items-center gap-2">
                <code className="break-all rounded bg-white px-2 py-1">{registered.secret}</code>
                <CopyButton text={registered.secret} />
              </dd>
            </div>
          </dl>
          <button type="button" className={`${buttonClass} mt-3`} onClick={() => setRegistered(null)}>
            {both("done")}
          </button>
        </div>
      )}

      {devices.length === 0 ? (
        <p className="text-sm text-zinc-500">{both("empty")}</p>
      ) : (
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-zinc-500">
            <tr>
              <th className="py-2 pr-3 font-medium">{both("name")}</th>
              <th className="py-2 pr-3 font-medium">{both("status")}</th>
              <th className="py-2 pr-3 font-medium">{both("lastSeen")}</th>
              <th />
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-100">
            {devices.map((d) => (
              <tr key={d.id}>
                <td className="py-2 pr-3">
                  {d.label}
                  <span className="block font-mono text-xs text-zinc-500">{d.id}</span>
                </td>
                <td className="py-2 pr-3">{both(d.status)}</td>
                <td className="py-2 pr-3 text-zinc-600">{d.last_seen_at ? formatDateTime(d.last_seen_at) : both("never")}</td>
                <td className="py-2 text-right">
                  {d.status === "ACTIVE" && (
                    <button
                      type="button"
                      className={subtleButtonClass}
                      disabled={busy}
                      onClick={() => run(() => api.revokeDevice(d.id))}
                    >
                      {both("revoke")}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <form onSubmit={register} className="mt-4 flex items-end gap-2">
        <div className="flex-1">
          <Field label="label">
            <input className={inputClass} value={label} onChange={(e) => setLabel(e.target.value)} maxLength={100} />
          </Field>
        </div>
        <button type="submit" className={buttonClass} disabled={busy || !label.trim()}>
          {both("registerDevice")}
        </button>
      </form>
    </Section>
  );
}
