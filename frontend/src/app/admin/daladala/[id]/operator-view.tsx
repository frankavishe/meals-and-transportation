"use client";

import Link from "next/link";
import { type FormEvent, use, useCallback, useEffect, useState } from "react";
import { ErrorText, Field, Section, buttonClass, inputClass, subtleButtonClass } from "@/app/admin/ui";
import { DeviceSecretPanel } from "@/components/device-secret";
import { type Device, type OperatorDetail, type Vehicle, api } from "@/lib/api";
import { formatDateTime, formatTzs } from "@/lib/format";
import { both } from "@/lib/i18n";
import { errorMessage } from "@/lib/idempotency";

type Actions = { onChange: () => void; onError: (e: string | null) => void };

export default function OperatorView({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [operator, setOperator] = useState<OperatorDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const refresh = useCallback(() => setVersion((v) => v + 1), []);

  useEffect(() => {
    let cancelled = false;
    api
      .operator(id)
      .then((o) => !cancelled && (setOperator(o), setError(null)))
      .catch((e) => !cancelled && setError(errorMessage(e)));
    return () => {
      cancelled = true;
    };
  }, [id, version]);

  if (!operator) {
    return error ? <ErrorText error={error} /> : <p className="text-sm text-zinc-500">{both("loading")}</p>;
  }

  const actions = { onChange: refresh, onError: setError };
  return (
    <div className="flex flex-col gap-6">
      <div>
        <Link href="/admin/daladala" className="text-sm text-emerald-700 hover:underline">
          ← {both("operators")}
        </Link>
        <h1 className="mt-2 text-2xl font-semibold tracking-tight">{operator.name}</h1>
        <p className="text-sm text-zinc-500">{both(operator.kind)}</p>
      </div>
      <ErrorText error={error} />
      <Routes operator={operator} {...actions} />
      <Vehicles operator={operator} {...actions} />
      <Conductors operator={operator} {...actions} />
    </div>
  );
}

/** Run an admin call, report its error, and refresh on success. */
function useAction({ onChange, onError }: Actions) {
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

// ---------------------------------------------------------------- routes

function Routes({ operator, ...actions }: Actions & { operator: OperatorDetail }) {
  const { busy, run } = useAction(actions);
  const [code, setCode] = useState("");
  const [stages, setStages] = useState("");
  const [passPrice, setPassPrice] = useState("");
  const names = stages
    .split("\n")
    .map((s) => s.trim())
    .filter(Boolean);

  async function create(e: FormEvent) {
    e.preventDefault();
    const ok = await run(() =>
      api.createRoute(operator.id, {
        latra_code: code.trim(),
        origin: names[0],
        destination: names[names.length - 1],
        stages: names,
        pass_price: passPrice ? Number(passPrice) : null,
      }),
    );
    if (ok) {
      setCode("");
      setStages("");
      setPassPrice("");
    }
  }

  return (
    <Section title="routes">
      {operator.routes.length === 0 ? (
        <p className="text-sm text-zinc-500">{both("empty")}</p>
      ) : (
        <ul className="divide-y divide-zinc-100 text-sm">
          {operator.routes.map((r) => (
            <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <Link href={`/admin/routes/${r.id}`} className="font-medium text-emerald-700 hover:underline">
                {r.latra_code} · {r.origin} → {r.destination}
              </Link>
              <span className="text-zinc-600">
                {r.fare_kind ? both(r.fare_kind) : <span className="text-amber-700">{both("noFare")}</span>}
                {" · "}
                {r.pass_price ? formatTzs(r.pass_price) : both("noPass")}
                {" · "}
                {both(r.active ? "active" : "inactive")}
              </span>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={create} className="mt-4 grid gap-3 sm:grid-cols-2">
        <Field label="routeCode">
          <input className={inputClass} value={code} onChange={(e) => setCode(e.target.value)} maxLength={20} placeholder="R-101" />
        </Field>
        <Field label="passPrice">
          <input
            className={inputClass}
            inputMode="numeric"
            value={passPrice}
            onChange={(e) => setPassPrice(e.target.value.replace(/\D/g, ""))}
          />
        </Field>
        <div className="sm:col-span-2">
          <Field label="stageList">
            <textarea
              className={`${inputClass} min-h-28`}
              value={stages}
              onChange={(e) => setStages(e.target.value)}
              placeholder={"Kimara\nUbungo\nMagomeni\nPosta"}
            />
          </Field>
        </div>
        <div className="sm:col-span-2">
          <button type="submit" className={buttonClass} disabled={busy || !code.trim() || names.length < 2}>
            {both("addRoute")}
          </button>
        </div>
      </form>
    </Section>
  );
}

// ---------------------------------------------------------------- vehicles and their terminals

function Vehicles({ operator, ...actions }: Actions & { operator: OperatorDetail }) {
  const { busy, run } = useAction(actions);
  const [plate, setPlate] = useState("");
  const [registered, setRegistered] = useState<{ device: Device; secret: string } | null>(null);

  async function create(e: FormEvent) {
    e.preventDefault();
    if (await run(() => api.createVehicle(operator.id, plate.trim()))) setPlate("");
  }

  const update = (v: Vehicle, body: Parameters<typeof api.updateVehicle>[1]) => run(() => api.updateVehicle(v.id, body));
  const register = (v: Vehicle) =>
    run(async () => setRegistered(await api.registerVehicleDevice(v.id, `${v.plate} conductor`)));

  return (
    <Section
      title="vehicles"
      aside={
        <Link href="/terminal/daladala" className="text-sm text-emerald-700 hover:underline" target="_blank">
          {both("openTerminal")} ↗
        </Link>
      }
    >
      {registered && (
        <DeviceSecretPanel id={registered.device.id} secret={registered.secret} onDone={() => setRegistered(null)} />
      )}
      {operator.vehicles.length === 0 ? (
        <p className="text-sm text-zinc-500">{both("empty")}</p>
      ) : (
        <div className="flex flex-col divide-y divide-zinc-100">
          {operator.vehicles.map((v) => (
            <div key={v.id} className="flex flex-col gap-2 py-3 text-sm">
              <div className="flex flex-wrap items-end gap-3">
                <span className="w-28 font-mono font-semibold">{v.plate}</span>
                <Field label="route">
                  <select
                    className={inputClass}
                    value={v.route_id ?? ""}
                    disabled={busy}
                    onChange={(e) => update(v, { route_id: e.target.value || null })}
                  >
                    <option value="">{both("unassigned")}</option>
                    {operator.routes.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.latra_code}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="conductor">
                  <select
                    className={inputClass}
                    value={v.conductor_id ?? ""}
                    disabled={busy}
                    onChange={(e) => update(v, { conductor_id: e.target.value || null })}
                  >
                    <option value="">{both("unassigned")}</option>
                    {operator.conductors.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                </Field>
                <button type="button" className={subtleButtonClass} disabled={busy} onClick={() => update(v, { active: !v.active })}>
                  {both(v.active ? "deactivate" : "activate")}
                </button>
                <button type="button" className={subtleButtonClass} disabled={busy} onClick={() => register(v)}>
                  {both("registerDevice")}
                </button>
                {!v.active && <span className="text-xs text-amber-700">{both("inactive")}</span>}
              </div>
              <VehicleDevices devices={operator.devices.filter((d) => d.vehicle_id === v.id)} busy={busy} run={run} />
            </div>
          ))}
        </div>
      )}
      <form onSubmit={create} className="mt-4 flex items-end gap-2">
        <div className="flex-1">
          <Field label="plate">
            <input className={inputClass} value={plate} onChange={(e) => setPlate(e.target.value)} maxLength={12} placeholder="T 123 ABC" />
          </Field>
        </div>
        <button type="submit" className={buttonClass} disabled={busy || !plate.trim()}>
          {both("addVehicle")}
        </button>
      </form>
    </Section>
  );
}

function VehicleDevices({
  devices,
  busy,
  run,
}: {
  devices: Device[];
  busy: boolean;
  run: (action: () => Promise<unknown>) => Promise<boolean>;
}) {
  if (devices.length === 0) return null;
  return (
    <ul className="ml-28 flex flex-col gap-1 text-xs text-zinc-600">
      {devices.map((d) => (
        <li key={d.id} className="flex flex-wrap items-center gap-3">
          <span>{d.label}</span>
          <span className="font-mono text-zinc-500">{d.id}</span>
          <span>{both(d.status)}</span>
          <span>
            {both("lastSeen")}: {d.last_seen_at ? formatDateTime(d.last_seen_at) : both("never")}
          </span>
          {d.status === "ACTIVE" && (
            <button type="button" className={subtleButtonClass} disabled={busy} onClick={() => run(() => api.revokeDevice(d.id))}>
              {both("revoke")}
            </button>
          )}
        </li>
      ))}
    </ul>
  );
}

// ---------------------------------------------------------------- conductors

function Conductors({ operator, ...actions }: Actions & { operator: OperatorDetail }) {
  const { busy, run } = useAction(actions);
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");

  async function create(e: FormEvent) {
    e.preventDefault();
    if (await run(() => api.createConductor(operator.id, { name: name.trim(), phone: phone.trim() }))) {
      setName("");
      setPhone("");
    }
  }

  return (
    <Section title="conductors">
      {operator.conductors.length === 0 ? (
        <p className="text-sm text-zinc-500">{both("empty")}</p>
      ) : (
        <ul className="divide-y divide-zinc-100 text-sm">
          {operator.conductors.map((c) => (
            <li key={c.id} className="flex justify-between py-2">
              <span>{c.name}</span>
              <span className="text-zinc-500">{c.phone}</span>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={create} className="mt-4 flex flex-wrap items-end gap-2">
        <div className="min-w-40 flex-1">
          <Field label="name">
            <input className={inputClass} value={name} onChange={(e) => setName(e.target.value)} maxLength={200} />
          </Field>
        </div>
        <div className="min-w-40 flex-1">
          <Field label="phone">
            <input className={inputClass} value={phone} onChange={(e) => setPhone(e.target.value)} inputMode="tel" placeholder="0712 345 678" />
          </Field>
        </div>
        <button type="submit" className={buttonClass} disabled={busy || !name.trim() || !phone.trim()}>
          {both("addConductor")}
        </button>
      </form>
    </Section>
  );
}
