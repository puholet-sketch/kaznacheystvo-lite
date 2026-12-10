let API_BASE = (import.meta.env.VITE_API_BASE || "").replace(/\/$/, "");
let apiReady: Promise<void> | null = null;

const TOKEN_KEY = "kazna_access_token";

/** Load optional runtime override from public/api-config.json (Pages / gh-pages). */
export function initApiBase(): Promise<void> {
  if (!apiReady) {
    apiReady = (async () => {
      try {
        const base = (import.meta.env.BASE_URL || "/").replace(/\/?$/, "/");
        const res = await fetch(`${base}api-config.json`, { cache: "no-store" });
        if (!res.ok) return;
        const j = (await res.json()) as { apiBase?: string };
        if (j.apiBase) API_BASE = String(j.apiBase).replace(/\/$/, "");
      } catch {
        /* keep VITE_API_BASE / same-origin */
      }
    })();
  }
  return apiReady;
}

export function getApiBase(): string {
  return API_BASE;
}

export function getAccessToken(): string {
  return localStorage.getItem(TOKEN_KEY) || "";
}

export function setAccessToken(token: string) {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  await initApiBase();
  const headers = new Headers(init?.headers || {});
  const token = getAccessToken();
  if (token) headers.set("X-Access-Token", token);
  const res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const j = await res.json();
      detail = j.detail || JSON.stringify(j);
    } catch {
      /* ignore */
    }
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export type Health = {
  ok: boolean;
  build?: string;
  store?: string;
  auth_required?: boolean;
  ollama?: { ok?: boolean; model_ready?: boolean; model_wanted?: string };
  ocr?: { ok?: boolean; paddleocr_loaded?: boolean; error?: string };
};

export type Fields = Record<string, string | number | null | undefined>;

export type JobResult = {
  mode?: string;
  ocr_engine?: string;
  ocr_text_preview?: string;
  ocr_char_count?: number;
  fields?: Fields;
  confidence?: {
    score: number;
    needs_hitl: boolean;
    checks?: Record<string, boolean>;
  };
};

export type Job = {
  id: string;
  filename: string;
  status: string;
  result?: JobResult | null;
  error?: string | null;
  payment_request_id?: string | null;
};

export type Org = {
  id: string;
  name: string;
  color?: string | null;
  inn?: string | null;
  kpp?: string | null;
  director_name?: string | null;
  finance_director_name?: string | null;
  is_active?: boolean;
};

export type BankAccount = {
  id: string;
  organization_id: string;
  label: string;
  account_number: string;
  bic?: string | null;
  bank_name?: string | null;
  balance: number;
  currency?: string;
  is_active?: boolean;
};

export type Counterparty = {
  id: string;
  name: string;
  inn?: string | null;
  kpp?: string | null;
  bic?: string | null;
  account?: string | null;
  bank_name?: string | null;
  notes?: string | null;
  is_active?: boolean;
};

export type Article = {
  id: string;
  code: string;
  title: string;
  is_active?: boolean;
};

export type PaymentRequest = {
  id: string;
  number: number;
  organization_id?: string | null;
  organization_name?: string | null;
  org_color?: string | null;
  applicant?: string | null;
  subject?: string | null;
  cost_article_id?: string | null;
  cost_article_code?: string | null;
  cost_article_title?: string | null;
  counterparty_id?: string | null;
  counterparty_name?: string | null;
  invoice_number?: string | null;
  invoice_date?: string | null;
  pay_by?: string | null;
  amount?: number | null;
  pay_from_account_id?: string | null;
  pay_from_label?: string | null;
  status: string;
  paid?: boolean;
  paid_at?: string | null;
  approved?: boolean;
  is_template?: boolean;
  send_to_payment?: boolean;
  source_file?: string | null;
  attachment_path?: string | null;
  created_at?: string | null;
  ocr_json?: unknown;
};

export type DashboardAccount = {
  account_id: string;
  organization_id: string;
  organization_name: string;
  organization_color: string;
  label: string;
  bank_name?: string | null;
  account_number: string;
  currency: string;
  balance: number;
  today_requests: number;
  after_payments: number;
};

export type Dashboard = {
  today: string;
  organizations: { id: string; name: string; color: string }[];
  accounts: DashboardAccount[];
  open_requests: { count: number; sum: number };
};

export type Sheet = {
  id: string;
  number: number;
  title: string;
  organization_name?: string | null;
  sheet_date?: string | null;
  status: string;
  total_amount: number;
  pdf_url?: string | null;
  created_at?: string | null;
  items?: Array<{
    id: string;
    seq: number;
    request_number?: number;
    invoice_number?: string | null;
    counterparty_name?: string | null;
    amount?: number | null;
    subject?: string | null;
    pay_by?: string | null;
  }>;
};

export type RequestFilters = {
  limit?: number;
  status?: string;
  organization_id?: string;
  q?: string;
  pay_by_from?: string;
  pay_by_to?: string;
  paid?: boolean;
  send_to_payment?: boolean;
  applicant?: string;
  counterparty?: string;
};

function qs(params: Record<string, string | number | boolean | undefined | null>) {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v === undefined || v === null || v === "") return;
    sp.set(k, String(v));
  });
  const s = sp.toString();
  return s ? `?${s}` : "";
}

export const api = {
  health: () => req<Health>("/health"),
  dashboard: (organization_id?: string) =>
    req<Dashboard>(`/api/v1/dashboard${qs({ organization_id })}`),
  listRequests: (filters: RequestFilters = {}) =>
    req<{ items: PaymentRequest[] }>(`/api/v1/requests${qs(filters)}`),
  getRequest: (id: string) => req<PaymentRequest>(`/api/v1/requests/${id}`),
  createRequest: (body: Partial<PaymentRequest> & Record<string, unknown>) =>
    req<PaymentRequest>("/api/v1/requests", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  updateRequest: (id: string, body: Partial<PaymentRequest> & Record<string, unknown>) =>
    req<PaymentRequest>(`/api/v1/requests/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  changeStatus: (id: string, status: string) =>
    req<PaymentRequest>(`/api/v1/requests/${id}/status`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    }),
  deleteRequest: (id: string) =>
    req<{ ok: boolean }>(`/api/v1/requests/${id}`, { method: "DELETE" }),
  listOrgs: () => req<{ items: Org[] }>("/api/v1/organizations"),
  createOrg: (body: Partial<Org> & { name: string }) =>
    req<Org>("/api/v1/organizations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  updateOrg: (id: string, body: Partial<Org> & { name: string }) =>
    req<Org>(`/api/v1/organizations/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  listAccounts: (organization_id?: string) =>
    req<{ items: BankAccount[] }>(`/api/v1/accounts${qs({ organization_id })}`),
  createAccount: (body: Partial<BankAccount> & { organization_id: string; label: string; account_number: string }) =>
    req<BankAccount>("/api/v1/accounts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  updateAccount: (id: string, body: Partial<BankAccount>) =>
    req<BankAccount>(`/api/v1/accounts/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  listCounterparties: () => req<{ items: Counterparty[] }>("/api/v1/counterparties"),
  createCounterparty: (body: Partial<Counterparty> & { name: string }) =>
    req<Counterparty>("/api/v1/counterparties", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  updateCounterparty: (id: string, body: Partial<Counterparty> & { name: string }) =>
    req<Counterparty>(`/api/v1/counterparties/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  listArticles: () => req<{ items: Article[] }>("/api/v1/articles"),
  createArticle: (body: { code: string; title: string }) =>
    req<Article>("/api/v1/articles", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  listSheets: () => req<{ items: Sheet[] }>("/api/v1/sheets"),
  getSheet: (id: string) => req<Sheet>(`/api/v1/sheets/${id}`),
  createSheet: (body: {
    title?: string;
    organization_id?: string;
    request_ids?: string[];
    include_attachments?: boolean;
  }) =>
    req<Sheet>("/api/v1/sheets", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  sheetPdfUrl: (id: string) => `${API_BASE}/api/v1/sheets/${id}/pdf`,
  getJob: (id: string) => req<Job>(`/api/v1/jobs/${id}`),
  upload: async (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return req<{ job_id: string; status: string; result: JobResult }>(
      "/api/v1/documents/upload",
      { method: "POST", body: fd }
    );
  },
  confirmJob: (jobId: string, fields: Fields, applicant?: string, organization_id?: string) =>
    req<{
      job_id: string;
      status: string;
      request: PaymentRequest | null;
      confidence: JobResult["confidence"];
    }>(`/api/v1/jobs/${jobId}/confirm`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        fields,
        applicant: applicant || "UI",
        create_request: true,
        organization_id,
      }),
    }),
  rejectJob: (jobId: string, reason?: string) =>
    req<{ job_id: string; status: string }>(`/api/v1/jobs/${jobId}/reject`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason: reason || "отклонено в UI" }),
    }),
};

export const FIELD_LABELS: Record<string, string> = {
  invoice_number: "№ счёта",
  invoice_date: "Дата счёта",
  payer_name: "Плательщик",
  payee_name: "Получатель",
  counterparty_name: "Контрагент",
  inn: "ИНН",
  kpp: "КПП",
  bic: "БИК",
  account: "Р/с",
  amount: "Сумма",
  vat: "НДС",
  subject: "Предмет / назначение",
  pay_by: "Оплатить до",
};

export const EDITABLE_KEYS = [
  "invoice_number",
  "invoice_date",
  "payer_name",
  "payee_name",
  "counterparty_name",
  "inn",
  "kpp",
  "bic",
  "account",
  "amount",
  "vat",
  "subject",
  "pay_by",
] as const;

export function statusLabel(s: string): string {
  const map: Record<string, string> = {
    draft: "Черновик",
    needs_review: "На проверке",
    approved: "Утверждена",
    to_pay: "К оплате",
    paid: "Оплачено",
    rejected: "Отклонена",
    needs_hitl: "Нужна проверка",
    done: "Готово",
    confirmed: "Подтверждено",
    processing: "Обработка",
    queued: "В очереди",
    error: "Ошибка",
  };
  return map[s] || s;
}

export function formatMoney(v?: number | null): string {
  if (v == null || Number.isNaN(v)) return "—";
  return new Intl.NumberFormat("ru-RU", {
    style: "currency",
    currency: "RUB",
    maximumFractionDigits: 2,
  }).format(v);
}

export function todayISO(): string {
  return new Date().toISOString().slice(0, 10);
}

export function rowHighlightClass(r: PaymentRequest): string {
  if (r.paid || r.status === "paid") return "row-paid";
  if (!r.pay_by) return "";
  const today = todayISO();
  if (r.pay_by < today) return "row-overdue";
  if (r.pay_by === today) return "row-today";
  return "";
}
