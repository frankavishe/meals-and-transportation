"use client";

import Link from "next/link";
import { type FormEvent, use, useCallback, useEffect, useState } from "react";
import { ErrorText, Field, L, Section, buttonClass, inputClass, subtleButtonClass } from "@/app/admin/ui";
import { StatusBadge } from "@/components/status-badge";
import {
  type Allergen,
  type CanteenSettings,
  type Pocket,
  type StatementPage,
  type StudentSummary,
  type TopUp,
  guardianApi,
} from "@/lib/api";
import { entryLabel, formatBalance, formatDateTime, formatTzs } from "@/lib/format";
import { both } from "@/lib/i18n";
import { errorMessage, useIdempotencyKey } from "@/lib/idempotency";
import { useGuardian } from "../../use-guardian";
import TransportSection from "./transport";

const POLL_MS = 3000;

export default function GuardianStudentView({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { token, guardian, onAuthError } = useGuardian();
  const [student, setStudent] = useState<StudentSummary | null>(null);
  const [topUps, setTopUps] = useState<TopUp[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const refresh = useCallback(() => setVersion((v) => v + 1), []);

  const fail = useCallback((e: unknown) => !onAuthError(e) && setError(errorMessage(e)), [onAuthError]);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    Promise.all([guardianApi.student(token, id), guardianApi.topUps(token, id)])
      .then(([s, t]) => {
        if (cancelled) return;
        setStudent(s);
        setTopUps(t);
        setError(null);
      })
      .catch((e) => !cancelled && fail(e));
    return () => {
      cancelled = true;
    };
  }, [token, id, version, fail]);

  // While a payment waits for the guardian's PIN, poll so the balance appears on its own.
  const pending = topUps.some((t) => t.status === "PENDING");
  useEffect(() => {
    if (!pending) return;
    const timer = setInterval(refresh, POLL_MS);
    return () => clearInterval(timer);
  }, [pending, refresh]);

  if (!token || !student) {
    return error ? <ErrorText error={error} /> : <p className="text-sm text-zinc-500">{both("loading")}</p>;
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <Link href="/guardian" className="text-sm text-emerald-700 hover:underline">
          ← {both("myStudents")}
        </Link>
        <h1 className="mt-2 text-2xl font-semibold tracking-tight">{student.full_name}</h1>
        <p className="text-sm text-zinc-600">
          {student.class_name} · {student.school_name}
        </p>
      </div>
      <ErrorText error={error} />

      <div className="grid gap-4 sm:grid-cols-2">
        <Tile label="meals" amount={student.balances.meals} />
        <Tile label="transit" amount={student.balances.transit} />
      </div>

      <TopUpSection
        token={token}
        studentId={student.id}
        defaultPhone={guardian?.phone ?? ""}
        onChange={refresh}
        onError={fail}
      />
      <TopUpHistory token={token} topUps={topUps} onChange={refresh} onError={fail} />
      <TransferSection token={token} studentId={student.id} onChange={refresh} onError={fail} />
      <CanteenSettingsSection token={token} studentId={student.id} onChange={refresh} onError={fail} />
      <TransportSection token={token} studentId={student.id} version={version} onChange={refresh} onError={fail} />
      <StatementSection token={token} studentId={student.id} version={version} onError={fail} />
    </div>
  );
}

function Tile({ label, amount }: { label: "meals" | "transit"; amount: number }) {
  return (
    <div className="rounded-lg border border-zinc-200 bg-white p-5">
      <p className="text-sm font-medium text-zinc-500">{both(label)}</p>
      <p className="mt-1 text-3xl font-semibold tabular-nums">{formatTzs(amount)}</p>
    </div>
  );
}

function PocketSelect({ value, onChange }: { value: Pocket; onChange: (p: Pocket) => void }) {
  return (
    <select className={inputClass} value={value} onChange={(e) => onChange(e.target.value as Pocket)}>
      <option value="MEALS">{both("meals")}</option>
      <option value="TRANSIT">{both("transit")}</option>
    </select>
  );
}

function parseAmount(value: string): number | null {
  const n = Number(value.replace(/[,\s]/g, ""));
  return Number.isInteger(n) && n > 0 ? n : null;
}

type ActionProps = { token: string; onChange: () => void; onError: (e: unknown) => void };

function TopUpSection({
  token,
  studentId,
  defaultPhone,
  onChange,
  onError,
}: ActionProps & { studentId: string; defaultPhone: string }) {
  const [pocket, setPocket] = useState<Pocket>("MEALS");
  const [amount, setAmount] = useState("");
  const [phone, setPhone] = useState(defaultPhone.replace(/^\+255/, "0"));
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const key = useIdempotencyKey();

  async function submit(e: FormEvent) {
    e.preventDefault();
    const value = parseAmount(amount);
    if (value === null) return onError(new Error(both("amount")));
    setBusy(true);
    try {
      const topUp = await guardianApi.startTopUp(token, key.current(), {
        student_id: studentId,
        pocket,
        amount: value,
        payer_phone: phone,
      });
      key.settle();
      setSent(topUp.status === "PENDING");
      setAmount("");
      onChange();
    } catch (err) {
      key.settle(err);
      onError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section title="topUp">
      <form onSubmit={submit} className="grid gap-3 sm:grid-cols-4 sm:items-end">
        <Field label="pocket">
          <PocketSelect value={pocket} onChange={setPocket} />
        </Field>
        <Field label="amount">
          <input
            className={inputClass}
            inputMode="numeric"
            placeholder="5,000"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            required
          />
        </Field>
        <Field label="payerPhone">
          <input
            className={inputClass}
            inputMode="tel"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            required
          />
        </Field>
        <button className={buttonClass} disabled={busy}>
          {both("pay")}
        </button>
      </form>
      <p className="mt-2 text-xs text-zinc-500">{both("topUpLimits")}</p>
      {sent && (
        <p className="mt-3 rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800">
          <L k="checkPhone" />
        </p>
      )}
    </Section>
  );
}

function TopUpHistory({ token, topUps, onChange, onError }: ActionProps & { topUps: TopUp[] }) {
  const [busy, setBusy] = useState<string | null>(null);

  async function run(id: string, action: () => Promise<unknown>) {
    setBusy(id);
    try {
      await action();
      onChange();
    } catch (e) {
      onError(e);
    } finally {
      setBusy(null);
    }
  }

  return (
    <Section title="topUps">
      {topUps.length === 0 ? (
        <p className="text-sm text-zinc-500">{both("empty")}</p>
      ) : (
        <ul className="divide-y divide-zinc-100">
          {topUps.map((t) => (
            <li key={t.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
              <div>
                <p className="font-medium tabular-nums">
                  {formatTzs(t.amount)} → {both(t.pocket === "MEALS" ? "meals" : "transit")}
                </p>
                <p className="text-xs text-zinc-500">
                  {formatDateTime(t.created_at)} · {t.payer_phone} · {t.order_reference}
                </p>
                {t.failure_reason && <p className="text-xs text-red-700">{t.failure_reason}</p>}
              </div>
              <div className="flex items-center gap-2">
                <StatusBadge status={t.status} />
                {t.status === "PENDING" && (
                  <button
                    type="button"
                    className={subtleButtonClass}
                    disabled={busy === t.id}
                    onClick={() => run(t.id, () => guardianApi.refreshTopUp(token, t.id))}
                  >
                    {both("checkStatus")}
                  </button>
                )}
                {t.status === "PENDING" && t.provider === "MOCK" && (
                  <>
                    <button
                      type="button"
                      className={subtleButtonClass}
                      disabled={busy === t.id}
                      onClick={() => run(t.id, () => guardianApi.simulateTopUp(t.id, "SUCCESS"))}
                    >
                      {both("simulateSuccess")}
                    </button>
                    <button
                      type="button"
                      className={subtleButtonClass}
                      disabled={busy === t.id}
                      onClick={() => run(t.id, () => guardianApi.simulateTopUp(t.id, "FAILED"))}
                    >
                      {both("simulateFailure")}
                    </button>
                  </>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

function TransferSection({ token, studentId, onChange, onError }: ActionProps & { studentId: string }) {
  const [from, setFrom] = useState<Pocket>("MEALS");
  const [amount, setAmount] = useState("");
  const [busy, setBusy] = useState(false);
  const key = useIdempotencyKey();
  const to: Pocket = from === "MEALS" ? "TRANSIT" : "MEALS";

  async function submit(e: FormEvent) {
    e.preventDefault();
    const value = parseAmount(amount);
    if (value === null) return onError(new Error(both("amount")));
    setBusy(true);
    try {
      await guardianApi.transfer(token, key.current(), {
        student_id: studentId,
        from_pocket: from,
        to_pocket: to,
        amount: value,
      });
      key.settle();
      setAmount("");
      onChange();
    } catch (err) {
      key.settle(err);
      onError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section title="transfer">
      <form onSubmit={submit} className="grid gap-3 sm:grid-cols-4 sm:items-end">
        <Field label="from">
          <PocketSelect value={from} onChange={setFrom} />
        </Field>
        <Field label="to">
          <input className={inputClass} value={both(to === "MEALS" ? "meals" : "transit")} disabled />
        </Field>
        <Field label="amount">
          <input
            className={inputClass}
            inputMode="numeric"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            required
          />
        </Field>
        <button className={buttonClass} disabled={busy}>
          {both("confirm")}
        </button>
      </form>
    </Section>
  );
}

function StatementSection({
  token,
  studentId,
  version,
  onError,
}: {
  token: string;
  studentId: string;
  version: number;
  onError: (e: unknown) => void;
}) {
  const [pocket, setPocket] = useState<Pocket>("MEALS");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<StatementPage | null>(null);
  const pageSize = 10;

  useEffect(() => {
    let cancelled = false;
    guardianApi
      .statement(token, studentId, { pocket, page, page_size: pageSize })
      .then((d) => !cancelled && setData(d))
      .catch((e) => !cancelled && onError(e));
    return () => {
      cancelled = true;
    };
  }, [token, studentId, pocket, page, version, onError]);

  const pages = data ? Math.max(1, Math.ceil(data.total / pageSize)) : 1;

  return (
    <Section
      title="statement"
      aside={
        <PocketSelect
          value={pocket}
          onChange={(p) => {
            setPocket(p);
            setPage(1);
          }}
        />
      }
    >
      {!data || data.items.length === 0 ? (
        <p className="text-sm text-zinc-500">{both(data ? "empty" : "loading")}</p>
      ) : (
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-zinc-500">
            <tr>
              <th className="py-2 font-medium">{both("date")}</th>
              <th className="py-2 font-medium">{both("type")}</th>
              <th className="py-2 text-right font-medium">{both("amount")}</th>
              <th className="py-2 text-right font-medium">{both("balanceAfter")}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-100">
            {data.items.map((line) => (
              <tr key={`${line.entry_id}-${line.amount}`}>
                <td className="py-2 text-zinc-600">{formatDateTime(line.created_at)}</td>
                <td className="py-2">{entryLabel(line.entry_type)}</td>
                <td className={`py-2 text-right tabular-nums ${line.amount < 0 ? "text-red-700" : "text-emerald-700"}`}>
                  {formatTzs(line.amount, true)}
                </td>
                <td className="py-2 text-right tabular-nums">{formatBalance(line.balance_after)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {pages > 1 && (
        <div className="mt-3 flex justify-end gap-2">
          <button type="button" className={subtleButtonClass} disabled={page <= 1} onClick={() => setPage(page - 1)}>
            {both("previous")}
          </button>
          <button
            type="button"
            className={subtleButtonClass}
            disabled={page >= pages}
            onClick={() => setPage(page + 1)}
          >
            {both("next")}
          </button>
        </div>
      )}
    </Section>
  );
}

/** Allergens and the guardian's daily canteen limit (spec 003, US4). */
function CanteenSettingsSection({ token, studentId, onChange, onError }: ActionProps & { studentId: string }) {
  const [settings, setSettings] = useState<CanteenSettings | null>(null);

  useEffect(() => {
    let cancelled = false;
    guardianApi
      .canteenSettings(token, studentId)
      .then((s) => !cancelled && setSettings(s))
      .catch((e) => !cancelled && onError(e));
    return () => {
      cancelled = true;
    };
  }, [token, studentId, onError]);

  if (!settings) return null;
  return (
    <Section title="canteenSettings">
      <AllergenForm
        key={settings.allergens.join(",")}
        token={token}
        studentId={studentId}
        settings={settings}
        onSaved={setSettings}
        onChange={onChange}
        onError={onError}
      />
      <LimitForm
        key={`limit-${settings.guardian_daily_meal_limit}`}
        token={token}
        studentId={studentId}
        settings={settings}
        onSaved={setSettings}
        onChange={onChange}
        onError={onError}
      />
    </Section>
  );
}

type SettingsFormProps = ActionProps & {
  studentId: string;
  settings: CanteenSettings;
  onSaved: (s: CanteenSettings) => void;
};

function AllergenForm({ token, studentId, settings, onSaved, onError }: SettingsFormProps) {
  const [chosen, setChosen] = useState<Allergen[]>(settings.allergens);
  const [busy, setBusy] = useState(false);
  const dirty = [...chosen].sort().join() !== [...settings.allergens].sort().join();

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      onSaved(await guardianApi.setAllergens(token, studentId, chosen));
    } catch (err) {
      onError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={save} className="flex flex-col gap-3">
      <div>
        <p className="text-sm font-medium text-zinc-700">
          <L k="allergens" />
        </p>
        <p className="mt-1 text-xs text-zinc-500">{both("allergensHelp")}</p>
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        {settings.allergen_options.map((a) => (
          <label key={a} className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={chosen.includes(a)}
              onChange={(e) => setChosen(e.target.checked ? [...chosen, a] : chosen.filter((x) => x !== a))}
            />
            {both(a)}
          </label>
        ))}
      </div>
      <div>
        <button className={buttonClass} disabled={busy || !dirty}>
          {both("save")}
        </button>
      </div>
    </form>
  );
}

function LimitForm({ token, studentId, settings, onSaved, onError }: SettingsFormProps) {
  const [value, setValue] = useState(settings.guardian_daily_meal_limit?.toString() ?? "");
  const [busy, setBusy] = useState(false);

  async function save(limit: number | null) {
    setBusy(true);
    try {
      onSaved(await guardianApi.setMealLimit(token, studentId, limit));
    } catch (err) {
      onError(err);
    } finally {
      setBusy(false);
    }
  }

  const limitText = (n: number | null) => (n === null ? both("noLimit") : formatTzs(n));

  return (
    <div className="mt-6 flex flex-col gap-3 border-t border-zinc-100 pt-5">
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          const amount = parseAmount(value);
          if (amount === null) return onError(new Error(both("dailyLimit")));
          save(amount);
        }}
      >
        <Field label="dailyLimit">
          <input className={`${inputClass} w-44`} inputMode="numeric" value={value} onChange={(e) => setValue(e.target.value)} />
        </Field>
        <button className={buttonClass} disabled={busy || !value.trim()}>
          {both("save")}
        </button>
        {settings.guardian_daily_meal_limit !== null && (
          <button type="button" className={subtleButtonClass} disabled={busy} onClick={() => save(null)}>
            {both("clearLimit")}
          </button>
        )}
      </form>
      <dl className="grid max-w-sm grid-cols-2 gap-y-1 text-sm">
        <dt className="text-zinc-500">{both("schoolLimit")}</dt>
        <dd className="text-right tabular-nums">{limitText(settings.school_daily_meal_limit)}</dd>
        <dt className="font-medium text-zinc-700">{both("effectiveLimit")}</dt>
        <dd className="text-right font-medium tabular-nums">{limitText(settings.effective_daily_meal_limit)}</dd>
      </dl>
      <p className="text-xs text-zinc-500">{both("lowerApplies")}</p>
    </div>
  );
}
