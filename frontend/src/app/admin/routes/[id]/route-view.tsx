"use client";

import Link from "next/link";
import { type FormEvent, use, useCallback, useEffect, useState } from "react";
import { ErrorText, Field, Section, buttonClass, inputClass, subtleButtonClass } from "@/app/admin/ui";
import { type Band, type FareKind, type TransitRoute, api } from "@/lib/api";
import { both } from "@/lib/i18n";
import { errorMessage } from "@/lib/idempotency";

type Actions = { route: TransitRoute; onSaved: (r: TransitRoute) => void; onError: (e: string | null) => void };

export default function RouteView({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [route, setRoute] = useState<TransitRoute | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .route(id)
      .then((r) => !cancelled && (setRoute(r), setError(null)))
      .catch((e) => !cancelled && setError(errorMessage(e)));
    return () => {
      cancelled = true;
    };
  }, [id]);

  const onSaved = useCallback((r: TransitRoute) => {
    setRoute(r);
    setError(null);
  }, []);

  if (!route) {
    return error ? <ErrorText error={error} /> : <p className="text-sm text-zinc-500">{both("loading")}</p>;
  }

  // Remount the editors when the saved route changes, so they start from what the server holds.
  const key = JSON.stringify([route.stages, route.bands, route.fare_kind, route.pass_price]);
  const actions = { route, onSaved, onError: setError };
  return (
    <div className="flex flex-col gap-6">
      <div>
        <Link href={`/admin/daladala/${route.operator_id}`} className="text-sm text-emerald-700 hover:underline">
          ← {both("operator")}
        </Link>
        <h1 className="mt-2 text-2xl font-semibold tracking-tight">
          {route.latra_code} · {route.origin} → {route.destination}
        </h1>
        <div className="mt-2 flex items-center gap-3 text-sm">
          <span>{both(route.active ? "active" : "inactive")}</span>
          <button
            type="button"
            className={subtleButtonClass}
            onClick={() => api.setRouteActive(route.id, !route.active).then(onSaved, (e) => setError(errorMessage(e)))}
          >
            {both(route.active ? "deactivate" : "activate")}
          </button>
        </div>
      </div>
      <ErrorText error={error} />
      <Stages key={`s${key}`} {...actions} />
      <Fare key={`f${key}`} {...actions} />
      <PassPrice key={`p${key}`} {...actions} />
    </div>
  );
}

function useSave({ onSaved, onError }: Pick<Actions, "onSaved" | "onError">) {
  const [busy, setBusy] = useState(false);
  const save = async (action: () => Promise<TransitRoute>) => {
    setBusy(true);
    try {
      onSaved(await action());
    } catch (e) {
      onError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return { busy, save };
}

function Stages({ route, ...actions }: Actions) {
  const { busy, save } = useSave(actions);
  const [text, setText] = useState(route.stages.map((s) => s.name).join("\n"));
  const names = text
    .split("\n")
    .map((s) => s.trim())
    .filter(Boolean);

  function submit(e: FormEvent) {
    e.preventDefault();
    save(() => api.setStages(route.id, names));
  }

  return (
    <Section title="stagesHeading">
      <form onSubmit={submit} className="flex flex-col gap-3">
        <Field label="stageList">
          <textarea className={`${inputClass} min-h-40 font-mono`} value={text} onChange={(e) => setText(e.target.value)} />
        </Field>
        <div>
          <button type="submit" className={buttonClass} disabled={busy || names.length < 2}>
            {both("save")}
          </button>
        </div>
      </form>
    </Section>
  );
}

const DEFAULT_BAND: Band = { stages: 1, adult_fare: 400, student_fare: 200 };

function Fare({ route, ...actions }: Actions) {
  const { busy, save } = useSave(actions);
  const [kind, setKind] = useState<FareKind>(route.fare_kind ?? "STAGE");
  const [bands, setBands] = useState<Band[]>(route.bands.length ? route.bands : [DEFAULT_BAND]);
  const shown = kind === "FLAT" ? bands.slice(0, 1) : bands;
  const valid = shown.every((b) => b.adult_fare > 0 && b.student_fare > 0 && b.student_fare <= b.adult_fare);

  function setBand(i: number, field: "adult_fare" | "student_fare", value: string) {
    setBands((all) => all.map((b, j) => (j === i ? { ...b, [field]: Number(value.replace(/\D/g, "")) } : b)));
  }

  function addBand() {
    setBands((all) => {
      const last = all[all.length - 1];
      return [...all, { stages: last.stages + 1, adult_fare: last.adult_fare, student_fare: last.student_fare }];
    });
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    save(() => api.setFare(route.id, { kind, bands: shown }));
  }

  return (
    <Section title="fareRule">
      {!route.fare_kind && <p className="mb-3 text-sm text-amber-700">{both("noFare")}</p>}
      <form onSubmit={submit} className="flex flex-col gap-3">
        <Field label="fareKind">
          <select className={inputClass} value={kind} onChange={(e) => setKind(e.target.value as FareKind)}>
            <option value="STAGE">{both("STAGE")}</option>
            <option value="FLAT">{both("FLAT")}</option>
          </select>
        </Field>
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-zinc-500">
            <tr>
              {kind === "STAGE" && <th className="py-2 pr-3 font-medium">{both("bandStages")}</th>}
              <th className="py-2 pr-3 font-medium">{both("adultFare")}</th>
              <th className="py-2 pr-3 font-medium">{both("studentFare")}</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((b, i) => (
              <tr key={b.stages}>
                {kind === "STAGE" && (
                  <td className="py-1 pr-3 tabular-nums">
                    {i === shown.length - 1 && shown.length > 1 ? `${b.stages}+` : b.stages}
                  </td>
                )}
                <td className="py-1 pr-3">
                  <input className={inputClass} inputMode="numeric" value={b.adult_fare || ""} onChange={(e) => setBand(i, "adult_fare", e.target.value)} />
                </td>
                <td className="py-1 pr-3">
                  <input className={inputClass} inputMode="numeric" value={b.student_fare || ""} onChange={(e) => setBand(i, "student_fare", e.target.value)} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="flex gap-2">
          {kind === "STAGE" && (
            <>
              <button type="button" className={subtleButtonClass} onClick={addBand} disabled={bands.length >= 40}>
                {both("addBand")}
              </button>
              <button
                type="button"
                className={subtleButtonClass}
                onClick={() => setBands((all) => all.slice(0, -1))}
                disabled={bands.length <= 1}
              >
                {both("removeBand")}
              </button>
            </>
          )}
          <button type="submit" className={buttonClass} disabled={busy || !valid}>
            {both("save")}
          </button>
        </div>
      </form>
    </Section>
  );
}

function PassPrice({ route, ...actions }: Actions) {
  const { busy, save } = useSave(actions);
  const [price, setPrice] = useState(route.pass_price ? String(route.pass_price) : "");

  function submit(e: FormEvent) {
    e.preventDefault();
    save(() => api.setPassPrice(route.id, price ? Number(price) : null));
  }

  return (
    <Section title="passPrice">
      <form onSubmit={submit} className="flex items-end gap-2">
        <div className="flex-1">
          <Field label="passPrice">
            <input
              className={inputClass}
              inputMode="numeric"
              value={price}
              placeholder={both("noPass")}
              onChange={(e) => setPrice(e.target.value.replace(/\D/g, ""))}
            />
          </Field>
        </div>
        <button type="submit" className={buttonClass} disabled={busy || price === "0"}>
          {both("save")}
        </button>
      </form>
    </Section>
  );
}
