const API_BASE = (import.meta.env.VITE_API_BASE || "").replace(/\/$/, "");

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, init);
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
  return res.json() as Promise<T>;
}

export type Health = {
  ok: boolean;
  build?: string;
  store?: string;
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

export type PaymentRequest = {
  id: string;
  number: number;
  applicant?: string | null;
  subject?: string | null;
  counterparty_name?: string | null;
  invoice_number?: string | null;
  invoice_date?: string | null;
  pay_by?: string | null;
  amount?: number | null;
  status: string;
  paid?: boolean;
  approved?: boolean;
  created_at?: string | null;
  ocr_json?: unknown;
};

export const api = {
  health: () => req<Health>("/health"),
  listRequests: (limit = 50) =>
    req<{ items: PaymentRequest[] }>(`/api/v1/requests?limit=${limit}`),
  getRequest: (id: string) => req<PaymentRequest>(`/api/v1/requests/${id}`),
  updateRequest: (id: string, body: Partial<PaymentRequest>) =>
    req<PaymentRequest>(`/api/v1/requests/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  getJob: (id: string) => req<Job>(`/api/v1/jobs/${id}`),
  upload: async (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return req<{ job_id: string; status: string; result: JobResult }>(
      "/api/v1/documents/upload",
      { method: "POST", body: fd }
    );
  },
  confirmJob: (jobId: string, fields: Fields, applicant?: string) =>
    req<{
      job_id: string;
      status: string;
      request: PaymentRequest | null;
      confidence: JobResult["confidence"];
    }>(`/api/v1/jobs/${jobId}/confirm`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ fields, applicant: applicant || "UI", create_request: true }),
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
  invoice_date: "Дата",
  payer_name: "Плательщик",
  payee_name: "Получатель",
  counterparty_name: "Контрагент",
  inn: "ИНН",
  kpp: "КПП",
  bic: "БИК",
  account: "Р/с",
  amount: "Сумма",
  vat: "НДС",
  subject: "Назначение",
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
    approved: "Утверждена",
    needs_hitl: "Нужна проверка",
    done: "Готово",
    confirmed: "Подтверждено",
    rejected: "Отклонено",
    processing: "Обработка",
    queued: "В очереди",
    error: "Ошибка",
    paid: "Оплачено",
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
