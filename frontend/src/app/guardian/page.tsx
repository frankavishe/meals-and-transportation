"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ErrorText, L } from "@/app/admin/ui";
import { type StudentSummary, guardianApi } from "@/lib/api";
import { formatBalance } from "@/lib/format";
import { both } from "@/lib/i18n";
import { errorMessage } from "@/lib/idempotency";
import { useGuardian } from "./use-guardian";

export default function GuardianHome() {
  const { token, onAuthError } = useGuardian();
  const [students, setStudents] = useState<StudentSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    guardianApi
      .students(token)
      .then((s) => !cancelled && (setStudents(s), setError(null)))
      .catch((e) => !cancelled && !onAuthError(e) && setError(errorMessage(e)));
    return () => {
      cancelled = true;
    };
  }, [token, onAuthError]);

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-semibold tracking-tight">
        <L k="myStudents" />
      </h1>
      <ErrorText error={error} />
      {students === null ? (
        !error && <p className="text-sm text-zinc-500">{both("loading")}</p>
      ) : students.length === 0 ? (
        <p className="text-sm text-zinc-600">
          <L k="noStudents" />
        </p>
      ) : (
        <ul className="grid gap-4 sm:grid-cols-2">
          {students.map((s) => (
            <li key={s.id}>
              <Link
                href={`/guardian/students/${s.id}`}
                className="block rounded-lg border border-zinc-200 bg-white p-5 hover:border-emerald-600"
              >
                <p className="font-medium">{s.full_name}</p>
                <p className="text-sm text-zinc-500">
                  {s.class_name} · {s.school_name}
                </p>
                <dl className="mt-4 grid grid-cols-2 gap-2 text-sm">
                  <div>
                    <dt className="text-zinc-500">{both("meals")}</dt>
                    <dd className="text-lg font-semibold tabular-nums">{formatBalance(s.balances.meals)}</dd>
                  </div>
                  <div>
                    <dt className="text-zinc-500">{both("transit")}</dt>
                    <dd className="text-lg font-semibold tabular-nums">{formatBalance(s.balances.transit)}</dd>
                  </div>
                </dl>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
