import type { TopUpStatus } from "@/lib/api";
import { both } from "@/lib/i18n";

const STATUS_STYLE: Record<TopUpStatus, string> = {
  PENDING: "bg-amber-50 text-amber-800",
  SUCCEEDED: "bg-emerald-50 text-emerald-800",
  FAILED: "bg-red-50 text-red-700",
  EXPIRED: "bg-zinc-100 text-zinc-600",
};

export function StatusBadge({ status }: { status: TopUpStatus }) {
  return (
    <span className={`whitespace-nowrap rounded px-2 py-0.5 text-xs font-medium ${STATUS_STYLE[status]}`}>
      {both(status)}
    </span>
  );
}
