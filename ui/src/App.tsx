import { useCallback, useEffect, useMemo, useState } from "react";
import {
  EDITABLE_KEYS,
  FIELD_LABELS,
  Fields,
  Health,
  JobResult,
  PaymentRequest,
  api,
  formatMoney,
  statusLabel,
} from "./api";

type View = "home" | "upload" | "review" | "requests";

const emptyFields = (): Fields =>
  Object.fromEntries(EDITABLE_KEYS.map((k) => [k, ""]));

export default function App() {
  const [view, setView] = useState<View>("home");
  const [health, setHealth] = useState<Health | null>(null);
  const [requests, setRequests] = useState<PaymentRequest[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [jobId, setJobId] = useState<string | null>(null);
  const [jobStatus, setJobStatus] = useState<string | null>(null);
  const [result, setResult] = useState<JobResult | null>(null);
  const [fields, setFields] = useState<Fields>(emptyFields());
  const [drag, setDrag] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const [h, list] = await Promise.all([api.health(), api.listRequests(80)]);
      setHealth(h);
      setRequests(list.items);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    void refresh();
    const t = setInterval(() => void refresh(), 20000);
    return () => clearInterval(t);
  }, [refresh]);

  const totals = useMemo(() => {
    const open = requests.filter((r) => !r.paid && r.status !== "rejected");
    const sum = open.reduce((acc, r) => acc + (r.amount || 0), 0);
    return { count: open.length, sum };
  }, [requests]);

  const onFile = async (file: File | null) => {
    if (!file) return;
    setError(null);
    setLoading(true);
    setView("upload");
    try {
      const res = await api.upload(file);
      setJobId(res.job_id);
      setJobStatus(res.status);
      setResult(res.result);
      const f = { ...emptyFields(), ...(res.result?.fields || {}) };
      setFields(f);
      setView("review");
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const onConfirm = async () => {
    if (!jobId) return;
    setLoading(true);
    setError(null);
    try {
      await api.confirmJob(jobId, fields);
      setView("requests");
      setJobId(null);
      setResult(null);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const onReject = async () => {
    if (!jobId) return;
    setLoading(true);
    setError(null);
    try {
      await api.rejectJob(jobId);
      setView("home");
      setJobId(null);
      setResult(null);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const healthOk = Boolean(health?.ok);
  const checks = result?.confidence?.checks || {};

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="mark" aria-hidden />
          <span className="brand-name">Казначейство Лайт</span>
        </div>
        <nav className="nav">
          <button className={view === "home" ? "active" : ""} onClick={() => setView("home")}>
            Обзор
          </button>
          <button className={view === "upload" || view === "review" ? "active" : ""} onClick={() => setView("upload")}>
            Загрузка
          </button>
          <button className={view === "requests" ? "active" : ""} onClick={() => setView("requests")}>
            Заявки
          </button>
        </nav>
        <div className="health-pill" title={health?.build || ""}>
          <span className={`dot ${healthOk ? "ok" : "bad"}`} />
          {healthOk ? "сервисы OK" : "сервисы…"}
          {health?.ocr?.ok === false ? " · OCR" : ""}
          {health?.ollama?.model_ready === false ? " · LLM" : ""}
        </div>
      </header>

      {error && <p className="error-banner">{error}</p>}

      {(view === "home" || view === "upload") && (
        <section className="hero">
          <div>
            <h1>Счёт → заявка без облачного OCR</h1>
            <p>
              Загрузите PDF или скан. OCR и локальная LLM извлекут реквизиты —
              вы проверите поля и создадите заявку на оплату.
            </p>
          </div>
          <div className="stats">
            <div className="stat">
              <div className="label">Открытые заявки</div>
              <div className="value">{totals.count}</div>
            </div>
            <div className="stat">
              <div className="label">К оплате</div>
              <div className="value">{formatMoney(totals.sum)}</div>
            </div>
          </div>
        </section>
      )}

      {(view === "home" || view === "upload") && (
        <section className="panel">
          <h2>Загрузить документ</h2>
          <div
            className={`dropzone ${drag ? "drag" : ""}`}
            onDragOver={(e) => {
              e.preventDefault();
              setDrag(true);
            }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDrag(false);
              void onFile(e.dataTransfer.files?.[0] || null);
            }}
            onClick={() => document.getElementById("file-input")?.click()}
            role="button"
            tabIndex={0}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                document.getElementById("file-input")?.click();
              }
            }}
          >
            <strong>{loading ? "Распознаём документ…" : "Перетащите PDF или изображение"}</strong>
            <span>или нажмите, чтобы выбрать файл · CPU OCR может занять 1–3 минуты</span>
            <input
              id="file-input"
              type="file"
              accept=".pdf,image/*"
              hidden
              onChange={(e) => void onFile(e.target.files?.[0] || null)}
            />
          </div>
          {loading && <p className="loading">OCR + LLM в работе…</p>}
        </section>
      )}

      {view === "review" && result && (
        <section className="panel">
          <h2>Проверка распознавания</h2>
          <div className="meta-row">
            <span className={`chip ${result.confidence?.needs_hitl ? "warn" : "ok"}`}>
              уверенность {Math.round((result.confidence?.score || 0) * 100)}%
              {result.confidence?.needs_hitl ? " · нужна проверка" : " · можно подтвердить"}
            </span>
            <span className="chip accent">{result.mode || "pipeline"}</span>
            {result.ocr_engine && <span className="chip">{result.ocr_engine}</span>}
            {jobStatus && <span className="chip">{statusLabel(jobStatus)}</span>}
          </div>

          <div className="grid-fields">
            {EDITABLE_KEYS.map((key) => {
              const bad = checks[key] === false;
              const val = fields[key] ?? "";
              return (
                <div className={`field ${bad ? "bad" : ""}`} key={key}>
                  <label htmlFor={key}>{FIELD_LABELS[key] || key}</label>
                  {key === "subject" ? (
                    <textarea
                      id={key}
                      rows={2}
                      value={String(val)}
                      onChange={(e) => setFields((f) => ({ ...f, [key]: e.target.value }))}
                    />
                  ) : (
                    <input
                      id={key}
                      value={String(val)}
                      onChange={(e) => setFields((f) => ({ ...f, [key]: e.target.value }))}
                    />
                  )}
                </div>
              );
            })}
          </div>

          {result.ocr_text_preview && (
            <>
              <h2 style={{ marginTop: "1.25rem" }}>Текст OCR</h2>
              <div className="ocr-box">{result.ocr_text_preview}</div>
            </>
          )}

          <div className="actions">
            <button className="btn btn-primary" disabled={loading} onClick={() => void onConfirm()}>
              Подтвердить и создать заявку
            </button>
            <button className="btn btn-danger" disabled={loading} onClick={() => void onReject()}>
              Отклонить
            </button>
            <button className="btn btn-ghost" onClick={() => setView("upload")}>
              Новый файл
            </button>
          </div>
        </section>
      )}

      {(view === "home" || view === "requests") && (
        <section className="panel" style={{ marginTop: view === "home" ? "1.25rem" : 0 }}>
          <h2>Заявки</h2>
          {requests.length === 0 ? (
            <p className="loading">Пока пусто — загрузите счёт, чтобы создать первую заявку.</p>
          ) : (
            <div className="table-wrap">
              <table className="requests">
                <thead>
                  <tr>
                    <th>№</th>
                    <th>Контрагент</th>
                    <th>Предмет</th>
                    <th>Сумма</th>
                    <th>Статус</th>
                    <th>Дата</th>
                  </tr>
                </thead>
                <tbody>
                  {requests.map((r) => (
                    <tr key={r.id}>
                      <td>{r.number}</td>
                      <td>{r.counterparty_name || "—"}</td>
                      <td>{r.subject || r.invoice_number || "—"}</td>
                      <td className="amount">{formatMoney(r.amount)}</td>
                      <td>
                        <span className={`status-badge ${r.status}`}>{statusLabel(r.status)}</span>
                      </td>
                      <td>{r.created_at ? new Date(r.created_at).toLocaleString("ru-RU") : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      <p className="footer-note">
        Self-host · Postgres · Tesseract · Ollama qwen2.5:3b · UI :3011 · API :3010
      </p>
    </div>
  );
}
