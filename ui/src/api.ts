let API_BASE = (import.meta.env.VITE_API_BASE || "").replace(/\/$/, "");
let apiReady: Promise<void> | null = null;

const TOKEN_KEY = "kazna_access_token";
export const LAN_UI_HINT = "http://192.168.1.39:3011";

function isLanHost(hostname: string): boolean {
  return (
    hostname === "localhost" ||
    hostname === "127.0.0.1" ||
    hostname.endsWith(".local") ||
    /^192\.168\./.test(hostname) ||
    /^10\./.test(hostname)
  );
}

type ApiConfigFile = {
  apiBase?: string;
  preferredApiBase?: string;
  fallbackApiBase?: string;
};

/** Load optional runtime override from public/api-config.json (Pages / CF UI). */
export function initApiBase(): Promise<void> {
  if (!apiReady) {
    apiReady = (async () => {
      try {
        // LAN UI (:3011) uses nginx same-origin proxy — don't force public tunnel.
        if (typeof location !== "undefined" && isLanHost(location.hostname)) {
          API_BASE = (import.meta.env.VITE_API_BASE || "").replace(/\/$/, "");
          return;
        }
        const baked = (import.meta.env.VITE_API_BASE || "").replace(/\/$/, "");
        if (baked) API_BASE = baked;
        const base = (import.meta.env.BASE_URL || "/").replace(/\/?$/, "/");
        const res = await fetch(`${base}api-config.json`, { cache: "no-store" });
        if (!res.ok) return;
        const j = (await res.json()) as ApiConfigFile;
        const primary = (j.preferredApiBase || j.apiBase || "").replace(/\/$/, "");
        if (primary) API_BASE = primary;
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

/** Human-readable network / API errors for banners. */
export function formatApiError(err: unknown): string {
  const raw = err instanceof Error ? err.message : String(err);
  const lower = raw.toLowerCase();
  if (
    lower.includes("failed to fetch") ||
    lower.includes("networkerror") ||
    lower.includes("load failed") ||
    lower.includes("network request failed")
  ) {
    const base = API_BASE || "(same-origin)";
    return (
      `Нет связи с API (${base}). Публичный туннель мог отвалиться. ` +
      `В локальной сети откройте ${LAN_UI_HINT} или нажмите «Повторить».`
    );
  }
  return raw;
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
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  } catch (e) {
    throw new Error(formatApiError(e));
  }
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

function xhrJson<T>(
  method: string,
  path: string,
  body: FormData | null,
  onUploadProgress?: (pct: number) => void
): Promise<T> {
  return initApiBase().then(
    () =>
      new Promise<T>((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        xhr.open(method, `${API_BASE}${path}`);
        const token = getAccessToken();
        if (token) xhr.setRequestHeader("X-Access-Token", token);
        xhr.upload.onprogress = (ev) => {
          if (!onUploadProgress || !ev.lengthComputable || ev.total <= 0) return;
          onUploadProgress(Math.min(100, Math.round((ev.loaded / ev.total) * 100)));
        };
        xhr.onload = () => {
          if (xhr.status === 204) {
            resolve(undefined as T);
            return;
          }
          let data: unknown = null;
          try {
            data = xhr.responseText ? JSON.parse(xhr.responseText) : null;
          } catch {
            data = xhr.responseText;
          }
          if (xhr.status >= 200 && xhr.status < 300) {
            resolve(data as T);
            return;
          }
          const detail =
            data && typeof data === "object" && data !== null && "detail" in data
              ? (data as { detail: unknown }).detail
              : xhr.statusText;
          reject(new Error(typeof detail === "string" ? detail : JSON.stringify(detail)));
        };
        xhr.onerror = () => reject(new Error(formatApiError(new Error("Failed to fetch"))));
        xhr.onabort = () => reject(new Error("Загрузка отменена"));
        xhr.send(body);
      })
  );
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
  hitl_required?: boolean;
  confidence_score?: number | null;
  created_at?: string | null;
  finished_at?: string | null;
};

export type UploadMeta = {
  job_id: string;
  status: string;
  request_id?: string;
  request_number?: number;
  hitl_required?: boolean;
  filename?: string;
  result?: JobResult | null;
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
  listJobs: (opts: { limit?: number; status?: string; hitl_only?: boolean; include_result?: boolean } = {}) =>
    req<{ items: Job[] }>(
      `/api/v1/jobs${qs({
        limit: opts.limit ?? 50,
        status: opts.status,
        hitl_only: opts.hitl_only,
        include_result: opts.include_result,
      })}`
    ),
  upload: async (
    file: File,
    organization_id?: string,
    onUploadProgress?: (pct: number) => void
  ) => {
    const fd = new FormData();
    fd.append("file", file);
    const q = organization_id ? `?organization_id=${encodeURIComponent(organization_id)}` : "";
    return xhrJson<UploadMeta>(
      "POST",
      `/api/v1/documents/upload${q}`,
      fd,
      onUploadProgress
    );
  },
  uploadBatch: async (
    files: File[],
    organization_id?: string,
    onUploadProgress?: (pct: number) => void
  ) => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    const q = organization_id ? `?organization_id=${encodeURIComponent(organization_id)}` : "";
    return xhrJson<{ count: number; items: UploadMeta[]; status: string }>(
      "POST",
      `/api/v1/documents/upload-batch${q}`,
      fd,
      onUploadProgress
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
  bulkConfirmJobs: (jobIds: string[], organization_id?: string, onlyHigh = true) =>
    req<{ confirmed: string[]; skipped: { job_id: string; reason: string }[]; count: number }>(
      "/api/v1/jobs/bulk-confirm",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          job_ids: jobIds,
          organization_id,
          only_high_confidence: onlyHigh,
          applicant: "UI",
        }),
      }
    ),
  bulkRejectJobs: (jobIds: string[], reason?: string) =>
    req<{ rejected: string[]; count: number }>("/api/v1/jobs/bulk-reject", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ job_ids: jobIds, reason: reason || "пакетное отклонение" }),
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

export type UploadTrackStage =
  | "queued"
  | "uploading"
  | "uploaded"
  | "ocr"
  | "llm"
  | "needs_hitl"
  | "done"
  | "error";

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
    processing: "OCR → LLM",
    uploaded: "На сервере",
    queued: "В очереди",
    uploading: "Загрузка",
    ocr: "OCR",
    llm: "LLM",
    error: "Ошибка",
  };
  return map[s] || s;
}

/** Map server job.status (+ local upload state) to UI pipeline stage. */
export function jobToTrackStage(
  status: string,
  opts?: { hasOcrText?: boolean; hasFields?: boolean }
): UploadTrackStage {
  switch (status) {
    case "queued":
      return "queued";
    case "uploading":
      return "uploading";
    case "uploaded":
      return "uploaded";
    case "processing":
      // API does not split OCR vs LLM — show llm once OCR text exists in result.
      if (opts?.hasFields) return "llm";
      if (opts?.hasOcrText) return "llm";
      return "ocr";
    case "needs_hitl":
      return "needs_hitl";
    case "done":
    case "confirmed":
      return "done";
    case "error":
      return "error";
    default:
      return "uploaded";
  }
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} Б`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} КБ`;
  return `${(n / (1024 * 1024)).toFixed(1)} МБ`;
}

export const UPLOAD_PIPELINE: UploadTrackStage[] = [
  "queued",
  "uploading",
  "uploaded",
  "ocr",
  "llm",
  "done",
];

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
