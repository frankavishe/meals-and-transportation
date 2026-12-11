export const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8010";

export type Pocket = "MEALS" | "TRANSIT";
export type Balances = { meals: number; transit: number };

export type School = {
  id: string;
  name: string;
  location: string | null;
  daily_meal_limit: number | null;
  created_at: string;
};
export type Guardian = { id: string; name: string; phone: string; created_at: string };

export type Card = {
  id: string;
  nfc_uid: string;
  student_id: string;
  status: "ACTIVE" | "BLOCKED" | "REPLACED";
  replaces_card_id: string | null;
  issued_at: string;
  updated_at: string;
  offline_limit_meals?: number | null;
  offline_limit_transit?: number | null;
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

export type TopUpStatus = "PENDING" | "SUCCEEDED" | "FAILED" | "EXPIRED";

export type TopUp = {
  id: string;
  student_id: string;
  student_name: string;
  guardian_id: string;
  pocket: Pocket;
  amount: number;
  payer_phone: string;
  provider: string;
  order_reference: string;
  status: TopUpStatus;
  provider_reference: string | null;
  failure_reason: string | null;
  journal_entry_id: string | null;
  created_at: string;
  updated_at: string;
  replayed: boolean;
};

export type AdminTopUp = TopUp & { guardian_name: string; school_id: string };
export type TopUpPage = { items: AdminTopUp[]; page: number; page_size: number; total: number };

export type Me = { id: string; name: string; phone: string };

// ---------------------------------------------------------------- canteen (Phase 3)

export const ALLERGENS = ["PEANUT", "TREE_NUT", "MILK", "EGG", "FISH", "SHELLFISH", "WHEAT", "SOY", "SESAME"] as const;
export type Allergen = (typeof ALLERGENS)[number];

export type Canteen = { id: string; school_id: string; name: string; created_at: string };
export type MealSession = { id: string; canteen_id: string; code: string; start_time: string; end_time: string };
export type MenuItem = {
  id: string;
  canteen_id: string;
  name: string;
  price: number;
  is_meal: boolean;
  allergens: Allergen[];
  active: boolean;
  created_at: string;
  updated_at: string;
};
export type Device = {
  id: string;
  kind: string;
  canteen_id: string | null;
  vehicle_id?: string | null;
  label: string;
  status: "ACTIVE" | "REVOKED";
  created_at: string;
  last_seen_at: string | null;
  revoked_at: string | null;
};
export type CanteenDetail = Canteen & { sessions: MealSession[]; items: MenuItem[]; devices: Device[] };
export type ItemInput = { name: string; price: number; is_meal: boolean; allergens: Allergen[] };

export type SaleStatus = "POSTED" | "VOIDED";
export type AdminSale = {
  id: string;
  client_sale_id: string;
  status: SaleStatus;
  student_id: string;
  student_name: string;
  first_name: string;
  canteen_id: string;
  device_id: string;
  device_label: string;
  session_code: string | null;
  items: { menu_item_id: string; name: string; unit_price: number; is_meal: boolean; qty: number }[];
  total: number;
  meals_balance_after: number;
  journal_entry_id: string;
  void_entry_id: string | null;
  void_reason: string | null;
  created_at: string;
  voided_at: string | null;
  replayed: boolean;
  offline?: boolean;
  device_seq?: number | null;
  synced_at?: string | null;
  device_tapped_at?: string | null;
};
export type SalePage = { items: AdminSale[]; page: number; page_size: number; total: number };

export type CanteenSettings = {
  allergens: Allergen[];
  guardian_daily_meal_limit: number | null;
  school_daily_meal_limit: number | null;
  effective_daily_meal_limit: number | null;
  allergen_options: Allergen[];
};
// ---------------------------------------------------------------- daladala (Phase 4)

export type FareKind = "FLAT" | "STAGE";
export type Operator = { id: string; name: string; kind: "SACCO" | "OWNER"; created_at: string };
export type Conductor = { id: string; operator_id: string; name: string; phone: string };
export type Vehicle = {
  id: string;
  operator_id: string;
  plate: string;
  route_id: string | null;
  conductor_id: string | null;
  active: boolean;
};
export type Band = { stages: number; adult_fare: number; student_fare: number };
export type RouteSummary = {
  id: string;
  operator_id: string;
  latra_code: string;
  origin: string;
  destination: string;
  active: boolean;
  fare_kind: FareKind | null;
  pass_price: number | null;
};
export type TransitRoute = RouteSummary & { stages: { seq: number; name: string }[]; bands: Band[] };
export type OperatorDetail = Operator & {
  vehicles: Vehicle[];
  conductors: Conductor[];
  routes: RouteSummary[];
  devices: Device[];
};
export type FareInput = { kind: FareKind; bands: Band[] };
export type RideStatus = "POSTED" | "VOIDED";
export type AdminRide = {
  id: string;
  client_ride_id: string;
  status: RideStatus;
  route_code: string;
  boarding_stage: string;
  alighting_stage: string | null;
  stages: number;
  fare: number;
  paid_with: "FARE" | "PASS";
  student_id: string;
  student_name: string;
  vehicle_id: string;
  vehicle_plate: string;
  operator_id: string;
  operator_name: string;
  device_id: string;
  journal_entry_id: string | null;
  void_entry_id: string | null;
  void_reason: string | null;
  created_at: string;
  voided_at: string | null;
  offline?: boolean;
  device_seq?: number | null;
  synced_at?: string | null;
  device_tapped_at?: string | null;
};
export type RidePage = { items: AdminRide[]; total: number };

export type TransitCaps = { daily_ride_cap: number | null; daily_spend_cap: number | null };
export type TransitPass = {
  id: string;
  route_id: string;
  route_code: string;
  operator_name: string;
  valid_from: string;
  valid_to: string;
  price: number;
  active: boolean;
  journal_entry_id: string;
};
export type TransitOverview = {
  transit_balance: number;
  caps: TransitCaps;
  today: { rides: number; spent: number };
  passes: TransitPass[];
  recent_rides: {
    created_at: string;
    route_code: string;
    boarding_stage: string;
    alighting_stage: string | null;
    fare: number;
    paid_with: "FARE" | "PASS";
    status: RideStatus;
  }[];
  pass_routes: { id: string; latra_code: string; origin: string; destination: string; operator_name: string; pass_price: number }[];
};

export type GuardianSession = { token: string; expires_at: string; guardian: Me };

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    /** The whole error body, for codes that carry extra fields (e.g. `menu_item_id`). */
    public data: Record<string, unknown> | null = null,
  ) {
    super(message);
  }
}

/** Turn a failed response body into an ApiError (shared by the signed terminal client). */
export function apiError(status: number, statusText: string, data: unknown): ApiError {
  const body = data && typeof data === "object" ? (data as Record<string, unknown>) : null;
  const detail = body?.detail;
  const message = Array.isArray(detail)
    ? detail.map((d: { loc?: string[]; msg: string }) => `${d.loc?.slice(-1)[0] ?? ""}: ${d.msg}`).join("; ")
    : typeof detail === "string"
      ? detail
      : statusText;
  return new ApiError(status, typeof body?.code === "string" ? body.code : "ERROR", message, body);
}

/** A fresh key per logical money action; reuse it when retrying the same action. */
export function idempotencyKey(): string {
  return crypto.randomUUID();
}

type Options = {
  method?: string;
  body?: unknown;
  idempotencyKey?: string;
  token?: string | null;
  query?: Record<string, string | number | undefined>;
};

async function request<T>(path: string, opts: Options = {}): Promise<T> {
  const url = new URL(path, BASE);
  for (const [k, v] of Object.entries(opts.query ?? {})) {
    if (v !== undefined && v !== "") url.searchParams.set(k, String(v));
  }
  const headers: Record<string, string> = {};
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  if (opts.idempotencyKey) headers["Idempotency-Key"] = opts.idempotencyKey;
  if (opts.token) headers["Authorization"] = `Bearer ${opts.token}`;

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
  if (!res.ok) throw apiError(res.status, res.statusText, data);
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

  adminTopUps: (query: { status?: TopUpStatus | ""; page?: number; page_size?: number } = {}) =>
    request<TopUpPage>("/admin/topups", { query }),

  setSchoolMealLimit: (schoolId: string, daily_meal_limit: number | null) =>
    request<School>(`/schools/${schoolId}/meal-limit`, { method: "PUT", body: { daily_meal_limit } }),
  canteens: (schoolId?: string) => request<Canteen[]>("/admin/canteens", { query: { school_id: schoolId } }),
  createCanteen: (body: { school_id: string; name: string }) =>
    request<Canteen>("/admin/canteens", { method: "POST", body }),
  canteen: (id: string) => request<CanteenDetail>(`/admin/canteens/${id}`),
  createSession: (canteenId: string, body: { code: string; start_time: string; end_time: string }) =>
    request<MealSession>(`/admin/canteens/${canteenId}/sessions`, { method: "POST", body }),
  updateSession: (id: string, body: { start_time?: string; end_time?: string }) =>
    request<MealSession>(`/admin/sessions/${id}`, { method: "PATCH", body }),
  deleteSession: (id: string) => request<null>(`/admin/sessions/${id}`, { method: "DELETE" }),
  createItem: (canteenId: string, body: ItemInput) =>
    request<MenuItem>(`/admin/canteens/${canteenId}/items`, { method: "POST", body }),
  updateItem: (id: string, body: Partial<ItemInput & { active: boolean }>) =>
    request<MenuItem>(`/admin/items/${id}`, { method: "PATCH", body }),
  registerDevice: (canteenId: string, label: string) =>
    request<{ device: Device; secret: string }>(`/admin/canteens/${canteenId}/devices`, {
      method: "POST",
      body: { label },
    }),
  revokeDevice: (id: string) => request<Device>(`/admin/devices/${id}/revoke`, { method: "POST" }),

  sales: (query: { canteen_id?: string; date?: string; status?: SaleStatus | ""; page?: number; page_size?: number }) =>
    request<SalePage>("/admin/sales", { query }),
  voidSale: (key: string, id: string, reason: string) =>
    request<AdminSale>(`/admin/sales/${id}/void`, { method: "POST", body: { reason }, idempotencyKey: key }),

  operators: () => request<Operator[]>("/admin/operators"),
  createOperator: (body: { name: string; kind: Operator["kind"] }) =>
    request<Operator>("/admin/operators", { method: "POST", body }),
  operator: (id: string) => request<OperatorDetail>(`/admin/operators/${id}`),
  createConductor: (operatorId: string, body: { name: string; phone: string }) =>
    request<Conductor>(`/admin/operators/${operatorId}/conductors`, { method: "POST", body }),
  createVehicle: (operatorId: string, plate: string) =>
    request<Vehicle>(`/admin/operators/${operatorId}/vehicles`, { method: "POST", body: { plate } }),
  updateVehicle: (id: string, body: Partial<Pick<Vehicle, "route_id" | "conductor_id" | "active">>) =>
    request<Vehicle>(`/admin/vehicles/${id}`, { method: "PATCH", body }),
  registerVehicleDevice: (vehicleId: string, label: string) =>
    request<{ device: Device; secret: string }>(`/admin/vehicles/${vehicleId}/devices`, {
      method: "POST",
      body: { label },
    }),
  createRoute: (
    operatorId: string,
    body: { latra_code: string; origin: string; destination: string; stages: string[]; fare?: FareInput; pass_price: number | null },
  ) => request<TransitRoute>(`/admin/operators/${operatorId}/routes`, { method: "POST", body }),
  route: (id: string) => request<TransitRoute>(`/admin/routes/${id}`),
  setRouteActive: (id: string, active: boolean) =>
    request<TransitRoute>(`/admin/routes/${id}`, { method: "PATCH", body: { active } }),
  setStages: (id: string, stages: string[]) =>
    request<TransitRoute>(`/admin/routes/${id}/stages`, { method: "PUT", body: { stages } }),
  setFare: (id: string, fare: FareInput) => request<TransitRoute>(`/admin/routes/${id}/fare`, { method: "PUT", body: fare }),
  setPassPrice: (id: string, pass_price: number | null) =>
    request<TransitRoute>(`/admin/routes/${id}/pass-price`, { method: "PUT", body: { pass_price } }),
  rides: (query: { operator_id?: string; date?: string; status?: RideStatus | ""; limit?: number; offset?: number }) =>
    request<RidePage>("/admin/rides", { query }),
  voidRide: (key: string, id: string, reason: string) =>
    request<AdminRide>(`/admin/rides/${id}/void`, { method: "POST", body: { reason }, idempotencyKey: key }),
};

// ---------------------------------------------------------------- offline sync (Phase 5)

export type OfflineLimits = { meals: number; transit: number };
export type CardOfflineLimits = {
  id: string;
  nfc_uid: string;
  status: string;
  offline_limit_meals: number | null;
  offline_limit_transit: number | null;
  effective_offline_limit_meals: number;
  effective_offline_limit_transit: number;
};
export type DeviceSync = {
  id: string;
  kind: "CANTEEN" | "DALADALA";
  label: string;
  status: string;
  place: string;
  last_seen_at: string | null;
  last_refresh_at: string | null;
  last_sync_at: string | null;
  reported_queue_length: number;
  max_seq: number;
  gaps: number[];
  gap_count: number;
  rejected_count: number;
  open_exceptions: number;
  lagging: boolean;
};
export type OfflineException = {
  id: string;
  device_id: string;
  device_label: string;
  kind: "SALE" | "RIDE";
  sale_id: string | null;
  ride_id: string | null;
  student_id: string;
  student_name: string;
  amount: number;
  tapped_at: string;
  synced_at: string | null;
  codes: string[];
  status: "OPEN" | "REVIEWED";
  note: string | null;
  reviewed_at: string | null;
  record_status: string;
};
export type ExceptionPage = { items: OfflineException[]; page: number; page_size: number; total: number };
export type SyncRejection = {
  id: string;
  device_id: string;
  device_label: string;
  client_id: string;
  seq: number;
  tapped_at: string;
  code: string;
  detail: string;
  payload: Record<string, unknown>;
  created_at: string;
};
export type RejectionPage = { items: SyncRejection[]; page: number; page_size: number; total: number };
export type NegativeBalance = {
  student_id: string;
  full_name: string;
  school_id: string;
  class_name: string;
  meals: number;
  transit: number;
};

export const offlineApi = {
  limits: () => request<OfflineLimits>("/admin/offline-limits"),
  setLimits: (body: OfflineLimits) => request<OfflineLimits>("/admin/offline-limits", { method: "PUT", body }),
  setCardLimits: (cardId: string, body: { meals: number | null; transit: number | null }) =>
    request<CardOfflineLimits>(`/admin/cards/${cardId}/offline-limits`, { method: "PUT", body }),
  devices: (kind?: "CANTEEN" | "DALADALA") => request<DeviceSync[]>("/admin/devices/sync", { query: { kind } }),
  exceptions: (query: { device_id?: string; day?: string; status?: "OPEN" | "REVIEWED" | ""; page?: number; page_size?: number }) =>
    request<ExceptionPage>("/admin/offline/exceptions", { query }),
  review: (id: string, note: string) =>
    request<OfflineException>(`/admin/offline/exceptions/${id}/review`, { method: "POST", body: { note } }),
  rejections: (query: { device_id?: string; day?: string; page?: number; page_size?: number }) =>
    request<RejectionPage>("/admin/offline/rejections", { query }),
  negativeBalances: () => request<NegativeBalance[]>("/admin/students/negative-balances"),
};

/** Guardian portal calls: every request carries the signed-in guardian's token. */
export const guardianApi = {
  requestCode: (phone: string) =>
    request<{ sent: boolean; dev_code: string | null }>("/auth/otp/request", { method: "POST", body: { phone } }),
  verifyCode: (phone: string, code: string) =>
    request<GuardianSession>("/auth/otp/verify", { method: "POST", body: { phone, code } }),

  me: (token: string) => request<Me>("/me", { token }),
  students: (token: string) => request<StudentSummary[]>("/me/students", { token }),
  student: (token: string, id: string) => request<StudentSummary>(`/me/students/${id}`, { token }),
  statement: (token: string, id: string, query: { pocket: Pocket; page?: number; page_size?: number }) =>
    request<StatementPage>(`/me/students/${id}/statement`, { token, query }),
  transfer: (
    token: string,
    key: string,
    body: { student_id: string; from_pocket: Pocket; to_pocket: Pocket; amount: number },
  ) => request<Entry>("/me/transfers", { method: "POST", body, token, idempotencyKey: key }),

  startTopUp: (
    token: string,
    key: string,
    body: { student_id: string; pocket: Pocket; amount: number; payer_phone: string },
  ) => request<TopUp>("/me/topups", { method: "POST", body, token, idempotencyKey: key }),
  topUps: (token: string, studentId?: string) =>
    request<TopUp[]>("/me/topups", { token, query: { student_id: studentId } }),
  refreshTopUp: (token: string, id: string) =>
    request<TopUp>(`/me/topups/${id}/refresh`, { method: "POST", token }),

  canteenSettings: (token: string, studentId: string) =>
    request<CanteenSettings>(`/me/students/${studentId}/canteen-settings`, { token }),
  setAllergens: (token: string, studentId: string, allergens: Allergen[]) =>
    request<CanteenSettings>(`/me/students/${studentId}/allergens`, { method: "PUT", body: { allergens }, token }),
  setMealLimit: (token: string, studentId: string, daily_meal_limit: number | null) =>
    request<CanteenSettings>(`/me/students/${studentId}/meal-limit`, {
      method: "PUT",
      body: { daily_meal_limit },
      token,
    }),

  transit: (token: string, studentId: string) => request<TransitOverview>(`/me/students/${studentId}/transit`, { token }),
  setTransitCaps: (token: string, studentId: string, caps: TransitCaps) =>
    request<TransitCaps>(`/me/students/${studentId}/transit-caps`, { method: "PUT", body: caps, token }),
  buyPass: (token: string, key: string, studentId: string, routeId: string) =>
    request<TransitPass & { transit_balance_after: number; replayed: boolean }>(`/me/students/${studentId}/passes`, {
      method: "POST",
      body: { route_id: routeId },
      token,
      idempotencyKey: key,
    }),

  /** Dev only: play the mock payment provider. */
  simulateTopUp: (id: string, outcome: "SUCCESS" | "FAILED") =>
    request<{ ok: boolean; status: string }>(`/dev/topups/${id}/simulate`, { method: "POST", body: { outcome } }),
};
