const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8010";

export type Pocket = "MEALS" | "TRANSIT";
export type Balances = { meals: number; transit: number };

export type School = { id: string; name: string; location: string | null; created_at: string };
export type Guardian = { id: string; name: string; phone: string; created_at: string };

export type Card = {
  id: string;
  nfc_uid: string;
  student_id: string;
  status: "ACTIVE" | "BLOCKED" | "REPLACED";
  replaces_card_id: string | null;
  issued_at: string;
  updated_at: string;
};

export type StudentSummary = {
  id: string;
  full_name: string;
  class_name: string;
  school_id: string;
  school_name: string;
  active_card_uid: string | null;
  balances: Balances;
  created_at: string;
};

export type StudentDetail = StudentSummary & { guardians: Guardian[]; cards: Card[] };

export type Entry = {
  id: string;
  entry_type: string;
  description: string;
  created_at: string;
  reverses_entry_id: string | null;
  postings: { account_id: string; account_kind: string; amount: number }[];
  replayed: boolean;
};

export type StatementLine = {
  entry_id: string;
  created_at: string;
  entry_type: string;
  description: string;
  amount: number;
  balance_after: number;
};

export type StatementPage = { items: StatementLine[]; page: number; page_size: number; total: number };

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

/** A fresh key per logical money action; reuse it when retrying the same action. */
export function idempotencyKey(): string {
  return crypto.randomUUID();
}

type Options = { method?: string; body?: unknown; idempotencyKey?: string; query?: Record<string, string | number | undefined> };

async function request<T>(path: string, opts: Options = {}): Promise<T> {
  const url = new URL(path, BASE);
  for (const [k, v] of Object.entries(opts.query ?? {})) {
    if (v !== undefined && v !== "") url.searchParams.set(k, String(v));
  }
  const headers: Record<string, string> = {};
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  if (opts.idempotencyKey) headers["Idempotency-Key"] = opts.idempotencyKey;

  let res: Response;
  try {
    res = await fetch(url, {
      method: opts.method ?? "GET",
      headers,
      body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, "NETWORK", "Cannot reach the API. Is it running on " + BASE + "?");
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = data?.detail;
    const message = Array.isArray(detail)
      ? detail.map((d: { loc?: string[]; msg: string }) => `${d.loc?.slice(-1)[0] ?? ""}: ${d.msg}`).join("; ")
      : (detail ?? res.statusText);
    throw new ApiError(res.status, data?.code ?? "ERROR", message);
  }
  return data as T;
}

export const api = {
  schools: () => request<School[]>("/schools"),
  createSchool: (body: { name: string; location?: string }) =>
    request<School>("/schools", { method: "POST", body }),

  guardians: () => request<Guardian[]>("/guardians"),
  createGuardian: (body: { name: string; phone: string }) =>
    request<Guardian>("/guardians", { method: "POST", body }),

  students: (query: { school_id?: string; q?: string } = {}) =>
    request<StudentSummary[]>("/students", { query }),
  student: (id: string) => request<StudentDetail>(`/students/${id}`),
  enrol: (body: { school_id: string; full_name: string; class_name: string; guardian_ids: string[] }) =>
    request<StudentDetail>("/students", { method: "POST", body }),
  statement: (id: string, query: { pocket: Pocket; from?: string; to?: string; page?: number; page_size?: number }) =>
    request<StatementPage>(`/students/${id}/statement`, { query }),

  issueCard: (studentId: string, nfc_uid: string) =>
    request<Card>(`/students/${studentId}/cards`, { method: "POST", body: { nfc_uid } }),
  blockCard: (cardId: string) => request<Card>(`/cards/${cardId}/block`, { method: "POST" }),
  unblockCard: (cardId: string) => request<Card>(`/cards/${cardId}/unblock`, { method: "POST" }),
  replaceCard: (cardId: string, new_nfc_uid: string) =>
    request<{ old: Card; new: Card }>(`/cards/${cardId}/replace`, { method: "POST", body: { new_nfc_uid } }),

  devCredit: (key: string, body: { student_id: string; pocket: Pocket; amount: number }) =>
    request<Entry>("/dev/credit", { method: "POST", body, idempotencyKey: key }),
  transfer: (
    key: string,
    body: { student_id: string; from_pocket: Pocket; to_pocket: Pocket; amount: number; guardian_id: string; guardian_authorised: boolean },
  ) => request<Entry>("/ledger/transfers", { method: "POST", body, idempotencyKey: key }),
  reverse: (key: string, entryId: string, reason: string) =>
    request<Entry>(`/ledger/entries/${entryId}/reverse`, { method: "POST", body: { reason }, idempotencyKey: key }),
};
