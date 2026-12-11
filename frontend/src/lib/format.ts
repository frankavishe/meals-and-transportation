const tzs = new Intl.NumberFormat("en-TZ", { maximumFractionDigits: 0 });

export function formatTzs(amount: number, signed = false): string {
  const sign = signed && amount > 0 ? "+" : amount < 0 ? "−" : "";
  return `${sign}TSh ${tzs.format(Math.abs(amount))}`;
}

/** A balance; a negative one is a debt from offline taps and is labelled as owed (spec 005). */
export function formatBalance(amount: number): string {
  return amount < 0 ? `${formatTzs(amount)} (owed / deni)` : formatTzs(amount);
}

const dateTime = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Africa/Dar_es_Salaam",
  day: "2-digit",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

export function formatDateTime(iso: string): string {
  return dateTime.format(new Date(iso));
}

const ENTRY_LABELS: Record<string, string> = {
  DEV_CREDIT: "Dev credit",
  POCKET_TRANSFER: "Pocket transfer",
  REVERSAL: "Reversal",
  TOPUP: "Mobile money top-up",
  MEAL_PURCHASE: "Canteen purchase",
  FARE_PAYMENT: "Daladala fare",
  PASS_PURCHASE: "Weekly daladala pass",
};

export function entryLabel(type: string): string {
  return ENTRY_LABELS[type] ?? type;
}
