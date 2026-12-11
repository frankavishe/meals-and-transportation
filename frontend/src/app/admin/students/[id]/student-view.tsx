"use client";

import Link from "next/link";
import { type FormEvent, use, useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError,
  type Card,
  type Guardian,
  type Pocket,
  type StatementPage,
  type StudentDetail,
  api,
  idempotencyKey,
  offlineApi,
} from "@/lib/api";
import { entryLabel, formatBalance, formatDateTime, formatTzs } from "@/lib/format";
import { both } from "@/lib/i18n";
import { ErrorText, Field, L, Section, buttonClass, inputClass, subtleButtonClass } from "../../ui";

function message(e: unknown): string {
  return e instanceof ApiError ? e.message : String(e);
}

/**
 * Holds one idempotency key per logical money action. The key is kept when the
 * request never reached the server (so a retry can't double-post) and renewed
 * once the server has answered.
 */
function useIdempotencyKey() {
  const ref = useRef<string | null>(null);
  return {
    current: () => (ref.current ??= idempotencyKey()),
    settle: (error?: unknown) => {
      if (!(error instanceof ApiError && error.code === "NETWORK")) ref.current = null;
    },
  };
}

export default function StudentView({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [student, setStudent] = useState<StudentDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const refresh = useCallback(() => setVersion((v) => v + 1), []);

  useEffect(() => {
    let cancelled = false;
    api
      .student(id)
      .then((s) => !cancelled && (setStudent(s), setError(null)))
      .catch((e) => !cancelled && setError(message(e)));
    return () => {
      cancelled = true;
    };
  }, [id, version]);

  if (!student) {
    return error ? <ErrorText error={error} /> : <p className="text-sm text-zinc-500">{both("loading")}</p>;
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <Link href="/admin/students" className="text-sm text-emerald-700 hover:underline">
          ← {both("back")}
        </Link>
        <h1 className="mt-2 text-2xl font-semibold tracking-tight">{student.full_name}</h1>
        <p className="text-sm text-zinc-600">
          {student.class_name} · {student.school_name} · {student.guardians.map((g) => `${g.name} ${g.phone}`).join(", ")}
        </p>
      </div>
      <ErrorText error={error} />

      <div className="grid gap-4 sm:grid-cols-2">
        <BalanceTile label="meals" amount={student.balances.meals} />
        <BalanceTile label="transit" amount={student.balances.transit} />
      </div>

      <div className="grid gap-6 md:grid-cols-2">
        <CardsSection student={student} onChange={refresh} />
        <TransferSection student={student} onChange={refresh} />
        <DevCreditSection studentId={student.id} onChange={refresh} />
      </div>

      <StatementSection studentId={student.id} version={version} onChange={refresh} />
    </div>
  );
}

function BalanceTile({ label, amount }: { label: "meals" | "transit"; amount: number }) {
  return (
    <div className="rounded-lg border border-zinc-200 bg-white p-5">
      <div className="text-sm font-medium text-zinc-600">
        <L k={label} />
      </div>
      <div className="mt-2 text-3xl font-semibold tabular-nums tracking-tight">{formatTzs(amount)}</div>
    </div>
  );
}

const STATUS_STYLE: Record<Card["status"], string> = {
  ACTIVE: "bg-emerald-50 text-emerald-800",
  BLOCKED: "bg-amber-50 text-amber-800",
  REPLACED: "bg-zinc-100 text-zinc-500",
};

/** Per-card offline limit override (spec 005 FR-008); empty means the system default. */
function OfflineLimitForm({ card, onSaved }: { card: Card; onSaved: () => void }) {
  const [meals, setMeals] = useState(card.offline_limit_meals?.toString() ?? "");
  const [transit, setTransit] = useState(card.offline_limit_transit?.toString() ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ok = (v: string) => v === "" || /^\d+$/.test(v);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await offlineApi.setCardLimits(card.id, {
        meals: meals === "" ? null : Number(meals),
        transit: transit === "" ? null : Number(transit),
      });
      onSaved();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="mt-2 flex flex-wrap items-end gap-2 text-xs">
      <span className="w-full font-medium text-zinc-600">
        {both("offlineLimitOverride")} <span className="font-normal text-zinc-400">({both("useDefault")})</span>
      </span>
      <label className="flex flex-col gap-0.5">
        {both("meals")}
        <input className={`${inputClass} w-28`} inputMode="numeric" value={meals} onChange={(e) => setMeals(e.target.value)} />
      </label>
      <label className="flex flex-col gap-0.5">
        {both("transit")}
        <input className={`${inputClass} w-28`} inputMode="numeric" value={transit} onChange={(e) => setTransit(e.target.value)} />
      </label>
      <button className={subtleButtonClass} disabled={busy || !ok(meals) || !ok(transit)}>
        {both("save")}
      </button>
      <ErrorText error={error} />
    </form>
  );
}

function CardsSection({ student, onChange }: { student: StudentDetail; onChange: () => void }) {
  const [uid, setUid] = useState("");
  const [replacing, setReplacing] = useState<string | null>(null);
  const [newUid, setNewUid] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      onChange();
      return true;
    } catch (e) {
      setError(message(e));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function issue(e: FormEvent) {
    e.preventDefault();
    if (await run(() => api.issueCard(student.id, uid))) setUid("");
  }

  async function replace(e: FormEvent, cardId: string) {
    e.preventDefault();
    if (await run(() => api.replaceCard(cardId, newUid))) {
      setReplacing(null);
      setNewUid("");
    }
  }

  return (
    <Section title="cards">
      <ul className="flex flex-col gap-2">
        {student.cards.length === 0 && <li className="text-sm text-zinc-500">{both("noCard")}</li>}
        {student.cards.map((c) => (
          <li key={c.id} className="rounded-md border border-zinc-100 p-2">
            <div className="flex items-center justify-between gap-2">
              <span className="font-mono text-sm">{c.nfc_uid}</span>
              <span className={`rounded px-2 py-0.5 text-xs font-medium ${STATUS_STYLE[c.status]}`}>{c.status}</span>
            </div>
            {c.status !== "REPLACED" && (
              <div className="mt-2 flex flex-wrap gap-2">
                {c.status === "ACTIVE" && (
                  <button className={subtleButtonClass} disabled={busy} onClick={() => run(() => api.blockCard(c.id))}>
                    {both("block")}
                  </button>
                )}
                {c.status === "BLOCKED" && (
                  <button className={subtleButtonClass} disabled={busy} onClick={() => run(() => api.unblockCard(c.id))}>
                    {both("unblock")}
                  </button>
                )}
                <button className={subtleButtonClass} disabled={busy} onClick={() => setReplacing(replacing === c.id ? null : c.id)}>
                  {both("replace")}
                </button>
              </div>
            )}
            {c.status === "ACTIVE" && <OfflineLimitForm card={c} onSaved={onChange} />}
            {replacing === c.id && (
              <form onSubmit={(e) => replace(e, c.id)} className="mt-2 flex gap-2">
                <input
                  required
                  aria-label="New card UID"
                  placeholder="04:A2:3B:1D"
                  className={`${inputClass} flex-1 font-mono`}
                  value={newUid}
                  onChange={(e) => setNewUid(e.target.value)}
                />
                <button className={buttonClass} disabled={busy}>
                  {both("confirm")}
                </button>
              </form>
            )}
          </li>
        ))}
      </ul>
      <form onSubmit={issue} className="mt-4 flex items-end gap-2">
        <div className="flex-1">
          <Field label="issueCard">
            <input
              required
              placeholder="04:A2:3B:1C"
              className={`${inputClass} font-mono`}
              value={uid}
              onChange={(e) => setUid(e.target.value)}
            />
          </Field>
        </div>
        <button className={buttonClass} disabled={busy}>
          {both("add")}
        </button>
      </form>
      <ErrorText error={error} />
    </Section>
  );
}

function PocketSelect({ value, onChange, label }: { value: Pocket; onChange: (p: Pocket) => void; label: "from" | "to" }) {
  return (
    <Field label={label}>
      <select className={inputClass} value={value} onChange={(e) => onChange(e.target.value as Pocket)}>
        <option value="MEALS">{both("meals")}</option>
        <option value="TRANSIT">{both("transit")}</option>
      </select>
    </Field>
  );
}

function TransferSection({ student, onChange }: { student: StudentDetail; onChange: () => void }) {
  const [from, setFrom] = useState<Pocket>("MEALS");
  const [amount, setAmount] = useState("");
  const [guardianId, setGuardianId] = useState(student.guardians[0]?.id ?? "");
  const [authorised, setAuthorised] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const key = useIdempotencyKey();
  const to: Pocket = from === "MEALS" ? "TRANSIT" : "MEALS";

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.transfer(key.current(), {
        student_id: student.id,
        from_pocket: from,
        to_pocket: to,
        amount: Number(amount),
        guardian_id: guardianId,
        guardian_authorised: authorised,
      });
      key.settle();
      setAmount("");
      setAuthorised(false);
      onChange();
    } catch (err) {
      key.settle(err);
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section title="transfer">
      <form onSubmit={submit} className="flex flex-col gap-3">
        <div className="grid grid-cols-2 gap-3">
          <PocketSelect label="from" value={from} onChange={setFrom} />
          <Field label="to">
            <input readOnly className={`${inputClass} bg-zinc-50`} value={both(to === "MEALS" ? "meals" : "transit")} />
          </Field>
        </div>
        <AmountInput value={amount} onChange={setAmount} />
        <Field label="guardian">
          <select required className={inputClass} value={guardianId} onChange={(e) => setGuardianId(e.target.value)}>
            {student.guardians.map((g: Guardian) => (
              <option key={g.id} value={g.id}>
                {g.name} ({g.phone})
              </option>
            ))}
          </select>
        </Field>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={authorised} onChange={(e) => setAuthorised(e.target.checked)} />
          <L k="authorised" />
        </label>
        <button className={buttonClass} disabled={busy || !authorised}>
          {both("transfer")}
        </button>
        <ErrorText error={error} />
      </form>
    </Section>
  );
}

function AmountInput({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <Field label="amount">
      <input
        required
        type="number"
        min={1}
        step={1}
        inputMode="numeric"
        className={`${inputClass} tabular-nums`}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
    </Field>
  );
}

function DevCreditSection({ studentId, onChange }: { studentId: string; onChange: () => void }) {
  const [pocket, setPocket] = useState<Pocket>("MEALS");
  const [amount, setAmount] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const key = useIdempotencyKey();

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.devCredit(key.current(), { student_id: studentId, pocket, amount: Number(amount) });
      key.settle();
      setAmount("");
      onChange();
    } catch (err) {
      key.settle(err);
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section title="devCredit">
      <form onSubmit={submit} className="flex flex-col gap-3">
        <p className="text-xs text-zinc-500">
          Stands in for mobile-money top-ups until Phase 2. Disabled outside development.
        </p>
        <div className="grid grid-cols-2 gap-3">
          <Field label="to">
            <select className={inputClass} value={pocket} onChange={(e) => setPocket(e.target.value as Pocket)}>
              <option value="MEALS">{both("meals")}</option>
              <option value="TRANSIT">{both("transit")}</option>
            </select>
          </Field>
          <AmountInput value={amount} onChange={setAmount} />
        </div>
        <button className={buttonClass} disabled={busy}>
          {both("credit")}
        </button>
        <ErrorText error={error} />
      </form>
    </Section>
  );
}

const PAGE_SIZE = 20;

function StatementSection({ studentId, version, onChange }: { studentId: string; version: number; onChange: () => void }) {
  const [pocket, setPocket] = useState<Pocket>("MEALS");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<StatementPage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reversing, setReversing] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const key = useIdempotencyKey();

  useEffect(() => {
    let cancelled = false;
    api
      .statement(studentId, { pocket, from: from || undefined, to: to || undefined, page, page_size: PAGE_SIZE })
      .then((d) => !cancelled && (setData(d), setError(null)))
      .catch((e) => !cancelled && setError(message(e)));
    return () => {
      cancelled = true;
    };
  }, [studentId, pocket, from, to, page, version]);

  async function reverse(e: FormEvent, entryId: string) {
    e.preventDefault();
    try {
      await api.reverse(key.current(), entryId, reason);
      key.settle();
      setReversing(null);
      setReason("");
      onChange();
    } catch (err) {
      key.settle(err);
      setError(message(err));
    }
  }

  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  return (
    <Section
      title="statement"
      aside={
        <div className="flex flex-wrap items-center gap-2">
          {(["MEALS", "TRANSIT"] as const).map((p) => (
            <button
              key={p}
              onClick={() => (setPocket(p), setPage(1))}
              className={`rounded-md px-3 py-1.5 text-sm font-medium ${
                pocket === p ? "bg-emerald-700 text-white" : "border border-zinc-300 text-zinc-700 hover:bg-zinc-50"
              }`}
            >
              {both(p === "MEALS" ? "meals" : "transit")}
            </button>
          ))}
          <input type="date" aria-label={both("from")} className={inputClass} value={from} onChange={(e) => (setFrom(e.target.value), setPage(1))} />
          <input type="date" aria-label={both("to")} className={inputClass} value={to} onChange={(e) => (setTo(e.target.value), setPage(1))} />
        </div>
      }
    >
      <ErrorText error={error} />
      {!data ? (
        <p className="text-sm text-zinc-500">{both("loading")}</p>
      ) : data.items.length === 0 ? (
        <p className="text-sm text-zinc-500">{both("empty")}</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-zinc-200 text-xs uppercase text-zinc-500">
              <tr>
                <th className="py-2 pr-4">{both("date")}</th>
                <th className="py-2 pr-4">{both("type")}</th>
                <th className="py-2 pr-4 text-right">{both("amount")}</th>
                <th className="py-2 pr-4 text-right">{both("balanceAfter")}</th>
                <th className="py-2" />
              </tr>
            </thead>
            <tbody>
              {data.items.map((line) => (
                <tr key={`${line.entry_id}-${line.balance_after}`} className="border-b border-zinc-100 align-top last:border-0">
                  <td className="py-2 pr-4 whitespace-nowrap text-zinc-600">{formatDateTime(line.created_at)}</td>
                  <td className="py-2 pr-4">
                    <div>{entryLabel(line.entry_type)}</div>
                    <div className="text-xs text-zinc-500">{line.description}</div>
                    {reversing === line.entry_id && (
                      <form onSubmit={(e) => reverse(e, line.entry_id)} className="mt-2 flex gap-2">
                        <input
                          required
                          autoFocus
                          placeholder={both("reason")}
                          className={`${inputClass} flex-1`}
                          value={reason}
                          onChange={(e) => setReason(e.target.value)}
                        />
                        <button className={buttonClass}>{both("confirm")}</button>
                        <button type="button" className={subtleButtonClass} onClick={() => setReversing(null)}>
                          {both("cancel")}
                        </button>
                      </form>
                    )}
                  </td>
                  <td className={`py-2 pr-4 text-right tabular-nums ${line.amount < 0 ? "text-red-700" : "text-emerald-700"}`}>
                    {formatTzs(line.amount, true)}
                  </td>
                  <td className="py-2 pr-4 text-right tabular-nums">{formatBalance(line.balance_after)}</td>
                  <td className="py-2 text-right">
                    {line.entry_type !== "REVERSAL" && reversing !== line.entry_id && (
                      <button className={subtleButtonClass} onClick={() => (setReversing(line.entry_id), setReason(""))}>
                        {both("reverse")}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="mt-3 flex items-center justify-between text-sm text-zinc-600">
            <span>
              {page} / {pages} · {data.total}
            </span>
            <div className="flex gap-2">
              <button className={subtleButtonClass} disabled={page <= 1} onClick={() => setPage(page - 1)}>
                {both("previous")}
              </button>
              <button className={subtleButtonClass} disabled={page >= pages} onClick={() => setPage(page + 1)}>
                {both("next")}
              </button>
            </div>
          </div>
        </div>
      )}
    </Section>
  );
}
