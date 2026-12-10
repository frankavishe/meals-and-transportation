"use client";

import Link from "next/link";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { ErrorText, Field, L, Section, buttonClass, inputClass, subtleButtonClass } from "@/app/admin/ui";
import { type Canteen, type School, api } from "@/lib/api";
import { formatTzs } from "@/lib/format";
import { both } from "@/lib/i18n";
import { errorMessage } from "@/lib/idempotency";

export default function AdminCanteensPage() {
  const [schools, setSchools] = useState<School[]>([]);
  const [schoolId, setSchoolId] = useState("");
  const [canteens, setCanteens] = useState<Canteen[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const refresh = useCallback(() => setVersion((v) => v + 1), []);

  useEffect(() => {
    let cancelled = false;
    api
      .schools()
      .then((s) => !cancelled && setSchools(s))
      .catch((e) => !cancelled && setError(errorMessage(e)));
    return () => {
      cancelled = true;
    };
  }, [version]);

  useEffect(() => {
    if (!schoolId) return;
    let cancelled = false;
    api
      .canteens(schoolId)
      .then((c) => !cancelled && (setCanteens(c), setError(null)))
      .catch((e) => !cancelled && setError(errorMessage(e)));
    return () => {
      cancelled = true;
    };
  }, [schoolId, version]);

  const school = schools.find((s) => s.id === schoolId) ?? null;

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-semibold tracking-tight">
        <L k="canteens" />
      </h1>
      <ErrorText error={error} />

      <Field label="school">
        <select
          className={inputClass}
          value={schoolId}
          onChange={(e) => {
            setCanteens(null);
            setSchoolId(e.target.value);
          }}
        >
          <option value="">{both("chooseSchool")}</option>
          {schools.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </select>
      </Field>

      {school && (
        <>
          <Section title="canteens">
            {!canteens ? (
              <p className="text-sm text-zinc-500">{both("loading")}</p>
            ) : canteens.length === 0 ? (
              <p className="text-sm text-zinc-500">{both("empty")}</p>
            ) : (
              <ul className="divide-y divide-zinc-100">
                {canteens.map((c) => (
                  <li key={c.id} className="py-2">
                    <Link href={`/admin/canteens/${c.id}`} className="font-medium text-emerald-700 hover:underline">
                      {c.name}
                    </Link>
                  </li>
                ))}
              </ul>
            )}
            <AddCanteen schoolId={school.id} onAdded={refresh} onError={setError} />
          </Section>
          <SchoolLimit key={school.id} school={school} onSaved={refresh} onError={setError} />
        </>
      )}
    </div>
  );
}

function AddCanteen({
  schoolId,
  onAdded,
  onError,
}: {
  schoolId: string;
  onAdded: () => void;
  onError: (e: string | null) => void;
}) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await api.createCanteen({ school_id: schoolId, name: name.trim() });
      setName("");
      onError(null);
      onAdded();
    } catch (err) {
      onError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="mt-4 flex items-end gap-2">
      <div className="flex-1">
        <Field label="name">
          <input className={inputClass} value={name} onChange={(e) => setName(e.target.value)} maxLength={200} />
        </Field>
      </div>
      <button type="submit" className={buttonClass} disabled={busy || !name.trim()}>
        {both("addCanteen")}
      </button>
    </form>
  );
}

function SchoolLimit({
  school,
  onSaved,
  onError,
}: {
  school: School;
  onSaved: () => void;
  onError: (e: string | null) => void;
}) {
  const [value, setValue] = useState(school.daily_meal_limit?.toString() ?? "");
  const [busy, setBusy] = useState(false);

  async function save(limit: number | null) {
    setBusy(true);
    try {
      await api.setSchoolMealLimit(school.id, limit);
      onError(null);
      onSaved();
    } catch (err) {
      onError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section title="schoolMealLimit">
      <p className="mb-3 text-sm text-zinc-600">{both("schoolMealLimitHelp")}</p>
      <p className="mb-3 text-sm">
        {school.daily_meal_limit === null ? both("noLimit") : formatTzs(school.daily_meal_limit)}
      </p>
      <form
        className="flex items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          save(Number(value));
        }}
      >
        <input
          className={`${inputClass} w-40`}
          inputMode="numeric"
          value={value}
          onChange={(e) => setValue(e.target.value.replace(/\D/g, ""))}
          aria-label={both("schoolMealLimit")}
        />
        <button type="submit" className={buttonClass} disabled={busy || !value || Number(value) <= 0}>
          {both("save")}
        </button>
        {school.daily_meal_limit !== null && (
          <button
            type="button"
            className={subtleButtonClass}
            disabled={busy}
            onClick={() => {
              setValue("");
              save(null);
            }}
          >
            {both("clearLimit")}
          </button>
        )}
      </form>
    </Section>
  );
}
