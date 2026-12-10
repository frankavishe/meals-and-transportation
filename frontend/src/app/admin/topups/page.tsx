"use client";

import { useEffect, useState } from "react";
import { ErrorText, L, Section, inputClass, subtleButtonClass } from "@/app/admin/ui";
import { StatusBadge } from "@/components/status-badge";
import { type TopUpPage, type TopUpStatus, api } from "@/lib/api";
import { formatDateTime, formatTzs } from "@/lib/format";
import { both } from "@/lib/i18n";
import { errorMessage } from "@/lib/idempotency";

const STATUSES: TopUpStatus[] = ["PENDING", "SUCCEEDED", "FAILED", "EXPIRED"];
const PAGE_SIZE = 20;

export default function AdminTopUpsPage() {
  const [status, setStatus] = useState<TopUpStatus | "">("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<TopUpPage | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .adminTopUps({ status, page, page_size: PAGE_SIZE })
      .then((d) => !cancelled && (setData(d), setError(null)))
      .catch((e) => !cancelled && setError(errorMessage(e)));
    return () => {
      cancelled = true;
    };
  }, [status, page]);

  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-semibold tracking-tight">
        <L k="topUps" />
      </h1>
      <ErrorText error={error} />
      <Section
        title="topUps"
        aside={
          <select
            className={inputClass}
            value={status}
            onChange={(e) => {
              setStatus(e.target.value as TopUpStatus | "");
              setPage(1);
            }}
          >
            <option value="">{both("allStatuses")}</option>
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {both(s)}
              </option>
            ))}
          </select>
        }
      >
        {!data || data.items.length === 0 ? (
          <p className="text-sm text-zinc-500">{both(data ? "empty" : "loading")}</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-zinc-500">
                <tr>
                  <th className="py-2 pr-3 font-medium">{both("date")}</th>
                  <th className="py-2 pr-3 font-medium">{both("student")}</th>
                  <th className="py-2 pr-3 font-medium">{both("guardian")}</th>
                  <th className="py-2 pr-3 font-medium">{both("pocket")}</th>
                  <th className="py-2 pr-3 text-right font-medium">{both("amount")}</th>
                  <th className="py-2 pr-3 font-medium">{both("status")}</th>
                  <th className="py-2 font-medium">{both("reference")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-100">
                {data.items.map((t) => (
                  <tr key={t.id} className="align-top">
                    <td className="py-2 pr-3 text-zinc-600">{formatDateTime(t.created_at)}</td>
                    <td className="py-2 pr-3">{t.student_name}</td>
                    <td className="py-2 pr-3">
                      {t.guardian_name}
                      <span className="block text-xs text-zinc-500">
                        {both("payer")}: {t.payer_phone}
                      </span>
                    </td>
                    <td className="py-2 pr-3">{both(t.pocket === "MEALS" ? "meals" : "transit")}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{formatTzs(t.amount)}</td>
                    <td className="py-2 pr-3">
                      <StatusBadge status={t.status} />
                      {t.failure_reason && (
                        <span className="mt-1 block max-w-48 text-xs text-red-700">{t.failure_reason}</span>
                      )}
                    </td>
                    <td className="py-2 font-mono text-xs text-zinc-600">{t.order_reference}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {pages > 1 && (
          <div className="mt-3 flex items-center justify-end gap-2 text-sm">
            <button type="button" className={subtleButtonClass} disabled={page <= 1} onClick={() => setPage(page - 1)}>
              {both("previous")}
            </button>
            <span className="text-zinc-500">
              {page} / {pages}
            </span>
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
    </div>
  );
}
