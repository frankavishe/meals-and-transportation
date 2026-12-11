"use client";

import Link from "next/link";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { ApiError, type Guardian, type School, type StudentSummary, api } from "@/lib/api";
import { formatBalance } from "@/lib/format";
import { both } from "@/lib/i18n";
import { ErrorText, Field, L, Section, buttonClass, inputClass } from "../ui";

function message(e: unknown): string {
  return e instanceof ApiError ? e.message : String(e);
}

export default function StudentsPage() {
  const [schools, setSchools] = useState<School[]>([]);
  const [guardians, setGuardians] = useState<Guardian[]>([]);
  const [students, setStudents] = useState<StudentSummary[] | null>(null);
  const [schoolFilter, setSchoolFilter] = useState("");
  const [query, setQuery] = useState("");
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    try {
      const [s, g, st] = await Promise.all([
        api.schools(),
        api.guardians(),
        api.students({ school_id: schoolFilter || undefined, q: query || undefined }),
      ]);
      setSchools(s);
      setGuardians(g);
      setStudents(st);
      setError(null);
    } catch (e) {
      setError(message(e));
    }
  }, [schoolFilter, query]);

  useEffect(() => {
    const timer = setTimeout(reload, 200);
    return () => clearTimeout(timer);
  }, [reload]);

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-semibold tracking-tight">
        <L k="students" />
      </h1>
      <ErrorText error={error} />

      <div className="grid gap-6 md:grid-cols-3">
        <SchoolForm onCreated={reload} />
        <GuardianForm onCreated={reload} />
        <EnrolForm schools={schools} guardians={guardians} onCreated={reload} />
      </div>

      <Section
        title="students"
        aside={
          <div className="flex gap-2">
            <select
              aria-label={both("school")}
              className={inputClass}
              value={schoolFilter}
              onChange={(e) => setSchoolFilter(e.target.value)}
            >
              <option value="">{both("allSchools")}</option>
              {schools.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
            <input
              aria-label={both("search")}
              placeholder={both("search")}
              className={inputClass}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
        }
      >
        {students === null ? (
          <p className="text-sm text-zinc-500">{both("loading")}</p>
        ) : students.length === 0 ? (
          <p className="text-sm text-zinc-500">{both("empty")}</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-zinc-200 text-xs uppercase text-zinc-500">
                <tr>
                  <th className="py-2 pr-4">{both("student")}</th>
                  <th className="py-2 pr-4">{both("school")}</th>
                  <th className="py-2 pr-4">{both("card")}</th>
                  <th className="py-2 pr-4 text-right">{both("meals")}</th>
                  <th className="py-2 text-right">{both("transit")}</th>
                </tr>
              </thead>
              <tbody>
                {students.map((s) => (
                  <tr key={s.id} className="border-b border-zinc-100 last:border-0">
                    <td className="py-2 pr-4">
                      <Link href={`/admin/students/${s.id}`} className="font-medium text-emerald-700 hover:underline">
                        {s.full_name}
                      </Link>
                      <div className="text-xs text-zinc-500">{s.class_name}</div>
                    </td>
                    <td className="py-2 pr-4">{s.school_name}</td>
                    <td className="py-2 pr-4 font-mono text-xs">
                      {s.active_card_uid ?? <span className="font-sans text-zinc-400">{both("noCard")}</span>}
                    </td>
                    <td className="py-2 pr-4 text-right tabular-nums">{formatBalance(s.balances.meals)}</td>
                    <td className="py-2 text-right tabular-nums">{formatBalance(s.balances.transit)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>
    </div>
  );
}

function useSubmit(action: () => Promise<void>) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, onSubmit };
}

function SchoolForm({ onCreated }: { onCreated: () => void }) {
  const [name, setName] = useState("");
  const [location, setLocation] = useState("");
  const { busy, error, onSubmit } = useSubmit(async () => {
    await api.createSchool({ name, location: location || undefined });
    setName("");
    setLocation("");
    onCreated();
  });
  return (
    <Section title="addSchool">
      <form onSubmit={onSubmit} className="flex flex-col gap-3">
        <Field label="name">
          <input required className={inputClass} value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="location">
          <input className={inputClass} value={location} onChange={(e) => setLocation(e.target.value)} placeholder="Kinondoni" />
        </Field>
        <button className={buttonClass} disabled={busy}>
          {both("add")}
        </button>
        <ErrorText error={error} />
      </form>
    </Section>
  );
}

function GuardianForm({ onCreated }: { onCreated: () => void }) {
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const { busy, error, onSubmit } = useSubmit(async () => {
    await api.createGuardian({ name, phone });
    setName("");
    setPhone("");
    onCreated();
  });
  return (
    <Section title="addGuardian">
      <form onSubmit={onSubmit} className="flex flex-col gap-3">
        <Field label="name">
          <input required className={inputClass} value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="phone">
          <input
            required
            inputMode="tel"
            className={inputClass}
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            placeholder="0712 345 678"
          />
        </Field>
        <button className={buttonClass} disabled={busy}>
          {both("add")}
        </button>
        <ErrorText error={error} />
      </form>
    </Section>
  );
}

function EnrolForm({
  schools,
  guardians,
  onCreated,
}: {
  schools: School[];
  guardians: Guardian[];
  onCreated: () => void;
}) {
  const [schoolId, setSchoolId] = useState("");
  const [guardianId, setGuardianId] = useState("");
  const [fullName, setFullName] = useState("");
  const [className, setClassName] = useState("");
  const { busy, error, onSubmit } = useSubmit(async () => {
    await api.enrol({ school_id: schoolId, full_name: fullName, class_name: className, guardian_ids: [guardianId] });
    setFullName("");
    setClassName("");
    onCreated();
  });
  return (
    <Section title="enrol">
      <form onSubmit={onSubmit} className="flex flex-col gap-3">
        <Field label="school">
          <select required className={inputClass} value={schoolId} onChange={(e) => setSchoolId(e.target.value)}>
            <option value="">—</option>
            {schools.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="guardian">
          <select required className={inputClass} value={guardianId} onChange={(e) => setGuardianId(e.target.value)}>
            <option value="">—</option>
            {guardians.map((g) => (
              <option key={g.id} value={g.id}>
                {g.name} ({g.phone})
              </option>
            ))}
          </select>
        </Field>
        <Field label="fullName">
          <input required className={inputClass} value={fullName} onChange={(e) => setFullName(e.target.value)} />
        </Field>
        <Field label="className">
          <input required className={inputClass} value={className} onChange={(e) => setClassName(e.target.value)} placeholder="Std 5" />
        </Field>
        <button className={buttonClass} disabled={busy}>
          {both("enrol")}
        </button>
        <ErrorText error={error} />
      </form>
    </Section>
  );
}
