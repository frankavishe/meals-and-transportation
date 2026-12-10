"use client";

import Link from "next/link";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { ErrorText, Field, L, Section, buttonClass, inputClass } from "@/app/admin/ui";
import { type Operator, api } from "@/lib/api";
import { both } from "@/lib/i18n";
import { errorMessage } from "@/lib/idempotency";

export default function AdminDaladalaPage() {
  const [operators, setOperators] = useState<Operator[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const refresh = useCallback(() => setVersion((v) => v + 1), []);
  const [name, setName] = useState("");
  const [kind, setKind] = useState<Operator["kind"]>("SACCO");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api
      .operators()
      .then((o) => !cancelled && (setOperators(o), setError(null)))
      .catch((e) => !cancelled && setError(errorMessage(e)));
    return () => {
      cancelled = true;
    };
  }, [version]);

  async function create(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await api.createOperator({ name: name.trim(), kind });
      setName("");
      refresh();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-semibold tracking-tight">
        <L k="daladala" />
      </h1>
      <ErrorText error={error} />
      <Section title="operators">
        {operators === null ? (
          <p className="text-sm text-zinc-500">{both("loading")}</p>
        ) : operators.length === 0 ? (
          <p className="text-sm text-zinc-500">{both("empty")}</p>
        ) : (
          <ul className="divide-y divide-zinc-100">
            {operators.map((o) => (
              <li key={o.id} className="flex items-center justify-between py-2 text-sm">
                <Link href={`/admin/daladala/${o.id}`} className="font-medium text-emerald-700 hover:underline">
                  {o.name}
                </Link>
                <span className="text-zinc-500">{both(o.kind)}</span>
              </li>
            ))}
          </ul>
        )}
        <form onSubmit={create} className="mt-4 flex flex-wrap items-end gap-2">
          <div className="min-w-48 flex-1">
            <Field label="name">
              <input className={inputClass} value={name} onChange={(e) => setName(e.target.value)} maxLength={200} />
            </Field>
          </div>
          <Field label="operatorKind">
            <select className={inputClass} value={kind} onChange={(e) => setKind(e.target.value as Operator["kind"])}>
              <option value="SACCO">{both("SACCO")}</option>
              <option value="OWNER">{both("OWNER")}</option>
            </select>
          </Field>
          <button type="submit" className={buttonClass} disabled={busy || !name.trim()}>
            {both("addOperator")}
          </button>
        </form>
      </Section>
    </div>
  );
}
