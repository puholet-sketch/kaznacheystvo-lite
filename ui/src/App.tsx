import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Article,
  BankAccount,
  Counterparty,
  Dashboard,
  EDITABLE_KEYS,
  FIELD_LABELS,
  Fields,
  Health,
  Job,
  JobResult,
  LAN_UI_HINT,
  Org,
  PaymentRequest,
  Sheet,
  UPLOAD_PIPELINE,
  UploadTrackStage,
  api,
  formatApiError,
  formatBytes,
  formatMoney,
  getAccessToken,
  getApiBase,
  jobToTrackStage,
  rowHighlightClass,
  setAccessToken,
  statusLabel,
  todayISO,
} from "./api";

type Page = "requests" | "sheets" | "settings" | "review";
type SettingsTab = "orgs" | "accounts" | "counterparties" | "articles" | "access";

type LocalUploadItem = {
  key: string;
  file: File;
  filename: string;
  size: number;
  stage: UploadTrackStage;
  uploadPct: number;
  jobId?: string;
  error?: string;
};

const ACCEPT_FILES = ".pdf,image/*,.png,.jpg,.jpeg,.webp,.tif,.tiff,.bmp";
const ACTIVE_JOB = new Set(["uploaded", "queued", "processing", "needs_hitl", "done", "error"]);
const PIPELINE_ACTIVE = new Set(["uploaded", "queued", "processing"]);

const emptyFields = (): Fields => Object.fromEntries(EDITABLE_KEYS.map((k) => [k, ""]));

const emptyRequestForm = (): Partial<PaymentRequest> & Record<string, unknown> => ({
  applicant: "",
  subject: "",
  organization_id: "",
  organization_name: "",
  counterparty_name: "",
  cost_article_id: "",
  invoice_number: "-",
  invoice_date: todayISO(),
  pay_by: todayISO(),
  amount: undefined,
  pay_from_account_id: "",
  paid: false,
  approved: false,
  is_template: false,
  send_to_payment: false,
  status: "draft",
});

export default function App() {
  const [page, setPage] = useState<Page>("requests");
  const [settingsTab, setSettingsTab] = useState<SettingsTab>("orgs");
  const [health, setHealth] = useState<Health | null>(null);
  const [dash, setDash] = useState<Dashboard | null>(null);
  const [requests, setRequests] = useState<PaymentRequest[]>([]);
  const [sheets, setSheets] = useState<Sheet[]>([]);
  const [orgs, setOrgs] = useState<Org[]>([]);
  const [accounts, setAccounts] = useState<BankAccount[]>([]);
  const [counterparties, setCounterparties] = useState<Counterparty[]>([]);
  const [articles, setArticles] = useState<Article[]>([]);
  const [orgFilter, setOrgFilter] = useState<string>("all");
  const [filters, setFilters] = useState({
    q: "",
    status: "",
    applicant: "",
    counterparty: "",
    pay_by_from: "",
    pay_by_to: "",
    send_only: false,
  });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [modal, setModal] = useState<"create" | "edit" | null>(null);
  const [form, setForm] = useState(emptyRequestForm());
  const [editId, setEditId] = useState<string | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);
  const [result, setResult] = useState<JobResult | null>(null);
  const [fields, setFields] = useState<Fields>(emptyFields());
  const [drag, setDrag] = useState(false);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [reviewQueue, setReviewQueue] = useState<Job[]>([]);
  const [reviewIndex, setReviewIndex] = useState(0);
  const [selectedJobIds, setSelectedJobIds] = useState<Set<string>>(new Set());
  const [uploadNote, setUploadNote] = useState<string | null>(null);
  const [uploadItems, setUploadItems] = useState<LocalUploadItem[]>([]);
  const [tokenDraft, setTokenDraft] = useState(getAccessToken());
  const [selectedSheet, setSelectedSheet] = useState<Sheet | null>(null);
  const lastFilesRef = useRef<File[]>([]);

  const patchUpload = useCallback((key: string, patch: Partial<LocalUploadItem>) => {
    setUploadItems((prev) => prev.map((it) => (it.key === key ? { ...it, ...patch } : it)));
  }, []);

  const refresh = useCallback(async () => {
    try {
      const orgId = orgFilter === "all" ? undefined : orgFilter;
      const [h, d, list, orgList, artList, cpList] = await Promise.all([
        api.health(),
        api.dashboard(orgId),
        api.listRequests({
          limit: 300,
          organization_id: orgId,
          q: filters.q || undefined,
          status: filters.status || undefined,
          applicant: filters.applicant || undefined,
          counterparty: filters.counterparty || undefined,
          pay_by_from: filters.pay_by_from || undefined,
          pay_by_to: filters.pay_by_to || undefined,
          send_to_payment: filters.send_only ? true : undefined,
        }),
        api.listOrgs(),
        api.listArticles(),
        api.listCounterparties(),
      ]);
      setHealth(h);
      setDash(d);
      setRequests(list.items);
      setOrgs(orgList.items);
      setArticles(artList.items);
      setCounterparties(cpList.items);
      if (orgId) {
        const acc = await api.listAccounts(orgId);
        setAccounts(acc.items);
      } else {
        const acc = await api.listAccounts();
        setAccounts(acc.items);
      }
      setError(null);
    } catch (e) {
      setError(formatApiError(e));
    }
  }, [orgFilter, filters]);

  const refreshSheets = useCallback(async () => {
    try {
      const s = await api.listSheets();
      setSheets(s.items);
    } catch (e) {
      setError(formatApiError(e));
    }
  }, []);

  const refreshJobs = useCallback(async () => {
    try {
      const list = await api.listJobs({ limit: 80, include_result: true });
      setJobs(list.items);
      const queue = list.items.filter(
        (j) => j.status === "needs_hitl" || (j.status === "done" && j.hitl_required)
      );
      setReviewQueue(queue);

      setUploadItems((prev) => {
        if (!prev.length) return prev;
        return prev.map((it) => {
          if (!it.jobId) return it;
          const job = list.items.find((j) => j.id === it.jobId);
          if (!job) return it;
          const hasOcr = Boolean(job.result?.ocr_text_preview || (job.result?.ocr_char_count ?? 0) > 0);
          const hasFields = Boolean(job.result?.fields && Object.keys(job.result.fields).length);
          const stage = jobToTrackStage(job.status, { hasOcrText: hasOcr, hasFields });
          return {
            ...it,
            stage,
            error: job.error || (stage === "error" ? it.error : undefined),
            uploadPct: stage === "uploading" ? it.uploadPct : stage === "queued" ? 0 : 100,
          };
        });
      });
    } catch {
      /* jobs optional while API boots */
    }
  }, []);

  const pipelineBusy = useMemo(
    () =>
      uploadItems.some((it) => !["done", "needs_hitl", "error"].includes(it.stage)) ||
      jobs.some((j) => PIPELINE_ACTIVE.has(j.status)),
    [uploadItems, jobs]
  );

  useEffect(() => {
    void refresh();
    void refreshJobs();
    const ms = pipelineBusy ? 2500 : 8000;
    const t = setInterval(() => {
      void refresh();
      void refreshJobs();
    }, ms);
    return () => clearInterval(t);
  }, [refresh, refreshJobs, pipelineBusy]);

  useEffect(() => {
    if (page === "sheets") void refreshSheets();
  }, [page, refreshSheets]);

  const orgAccounts = useMemo(() => {
    if (!form.organization_id) return accounts;
    return accounts.filter((a) => a.organization_id === form.organization_id);
  }, [accounts, form.organization_id]);

  const openJobReview = useCallback(async (id: string, queue?: Job[]) => {
    setError(null);
    setLoading(true);
    try {
      const job = await api.getJob(id);
      setJobId(job.id);
      setResult(job.result || null);
      setFields({ ...emptyFields(), ...(job.result?.fields || {}) });
      if (queue) {
        const idx = queue.findIndex((j) => j.id === id);
        setReviewIndex(idx >= 0 ? idx : 0);
      }
      setPage("review");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  const onFiles = async (fileList: FileList | File[] | null) => {
    if (!fileList) return;
    const files = Array.from(fileList).filter((f) => f.size > 0);
    if (!files.length) return;
    lastFilesRef.current = files;
    setError(null);
    setUploadNote(null);
    setLoading(true);
    setPage("requests");

    const stamp = Date.now();
    const local: LocalUploadItem[] = files.map((file, i) => ({
      key: `${stamp}-${i}-${file.name}`,
      file,
      filename: file.name,
      size: file.size,
      stage: "queued",
      uploadPct: 0,
    }));
    setUploadItems(local);

    const orgId = orgFilter !== "all" ? orgFilter : undefined;
    let okCount = 0;
    try {
      // Per-file XHR: real upload %; then server jobs drive OCR/LLM stages.
      for (const item of local) {
        patchUpload(item.key, { stage: "uploading", uploadPct: 0, error: undefined });
        try {
          const res = await api.upload(item.file, orgId, (pct) => {
            patchUpload(item.key, { stage: "uploading", uploadPct: pct });
          });
          okCount += 1;
          patchUpload(item.key, {
            stage: "uploaded",
            uploadPct: 100,
            jobId: res.job_id,
          });
        } catch (e) {
          const msg = formatApiError(e);
          patchUpload(item.key, { stage: "error", error: msg });
          setError(msg);
        }
      }
      if (okCount > 0) {
        setUploadNote(
          okCount === files.length
            ? `Загружено ${okCount} файл(ов) — идёт OCR → LLM`
            : `Загружено ${okCount} из ${files.length}; остальные с ошибкой`
        );
      } else {
        setUploadNote(null);
      }
      await Promise.all([refresh(), refreshJobs()]);
    } catch (e) {
      const msg = formatApiError(e);
      setError(msg);
      setUploadNote(null);
      setUploadItems((prev) =>
        prev.map((it) =>
          ["done", "needs_hitl", "error"].includes(it.stage)
            ? it
            : { ...it, stage: "error", error: msg }
        )
      );
    } finally {
      setLoading(false);
    }
  };

  const retryLastUpload = () => {
    setError(null);
    if (lastFilesRef.current.length) void onFiles(lastFilesRef.current);
    else void refresh();
  };

  const openCreate = () => {
    const f = emptyRequestForm();
    if (orgFilter !== "all") {
      f.organization_id = orgFilter;
      const o = orgs.find((x) => x.id === orgFilter);
      f.organization_name = o?.name || "";
    } else if (orgs[0]) {
      f.organization_id = orgs[0].id;
      f.organization_name = orgs[0].name;
    }
    setForm(f);
    setEditId(null);
    setModal("create");
  };

  const openEdit = (r: PaymentRequest) => {
    setForm({ ...r });
    setEditId(r.id);
    setModal("edit");
  };

  const saveRequest = async (e: FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const payload = {
        ...form,
        amount: form.amount == null ? null : Number(form.amount),
        organization_id: form.organization_id || null,
        cost_article_id: form.cost_article_id || null,
        pay_from_account_id: form.pay_from_account_id || null,
      };
      if (editId) await api.updateRequest(editId, payload);
      else await api.createRequest(payload);
      setModal(null);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  const toggleSend = async (r: PaymentRequest) => {
    try {
      await api.updateRequest(r.id, {
        send_to_payment: !r.send_to_payment,
        status: !r.send_to_payment ? "to_pay" : r.status === "to_pay" ? "approved" : r.status,
      });
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const togglePaid = async (r: PaymentRequest) => {
    try {
      if (!r.paid) await api.changeStatus(r.id, "paid");
      else await api.updateRequest(r.id, { paid: false, status: "to_pay", paid_at: null });
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const createSheet = async () => {
    setLoading(true);
    setError(null);
    try {
      const sheet = await api.createSheet({
        organization_id: orgFilter === "all" ? undefined : orgFilter,
        include_attachments: true,
      });
      setPage("sheets");
      await refreshSheets();
      setSelectedSheet(await api.getSheet(sheet.id));
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  const advanceReview = async (fromId: string) => {
    await refreshJobs();
    const list = await api.listJobs({ limit: 80, include_result: true });
    const queue = list.items.filter(
      (j) => j.status === "needs_hitl" || (j.status === "done" && j.hitl_required)
    );
    setReviewQueue(queue);
    const next = queue.find((j) => j.id !== fromId) || queue[0];
    if (next) {
      await openJobReview(next.id, queue);
    } else {
      setJobId(null);
      setResult(null);
      setPage("requests");
    }
    await refresh();
  };

  const onConfirmOcr = async () => {
    if (!jobId) return;
    setLoading(true);
    setError(null);
    try {
      const cur = jobId;
      await api.confirmJob(
        jobId,
        fields,
        "UI",
        orgFilter !== "all" ? orgFilter : orgs[0]?.id
      );
      await advanceReview(cur);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  const onRejectOcr = async () => {
    if (!jobId) return;
    setLoading(true);
    setError(null);
    try {
      const cur = jobId;
      await api.rejectJob(jobId);
      await advanceReview(cur);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  const goReviewNav = async (delta: number) => {
    if (!reviewQueue.length) return;
    const nextIdx = Math.max(0, Math.min(reviewQueue.length - 1, reviewIndex + delta));
    setReviewIndex(nextIdx);
    await openJobReview(reviewQueue[nextIdx].id, reviewQueue);
  };

  const toggleJobSelect = (id: string) => {
    setSelectedJobIds((prev) => {
      const n = new Set(prev);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  };

  const bulkConfirmSafe = async () => {
    const ids = [...selectedJobIds];
    if (!ids.length) return;
    setLoading(true);
    try {
      const res = await api.bulkConfirmJobs(
        ids,
        orgFilter !== "all" ? orgFilter : orgs[0]?.id,
        true
      );
      setUploadNote(
        `Пакетно подтверждено: ${res.count}` +
          (res.skipped.length ? `, пропущено: ${res.skipped.length} (нужна ручная проверка)` : "")
      );
      setSelectedJobIds(new Set());
      await Promise.all([refresh(), refreshJobs()]);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const bulkRejectSelected = async () => {
    const ids = [...selectedJobIds];
    if (!ids.length) return;
    setLoading(true);
    try {
      const res = await api.bulkRejectJobs(ids);
      setUploadNote(`Пакетно отклонено: ${res.count}`);
      setSelectedJobIds(new Set());
      await Promise.all([refresh(), refreshJobs()]);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const healthOk = Boolean(health?.ok);
  const checks = result?.confidence?.checks || {};
  const sendCount = requests.filter((r) => r.send_to_payment && !r.paid).length;

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="mark" aria-hidden />
          <div>
            <div className="brand-name">Казначейство Лайт</div>
            <div className="brand-sub">заявки · ведомости</div>
          </div>
        </div>
        <nav className="side-nav">
          <button className={page === "requests" || page === "review" ? "active" : ""} onClick={() => setPage("requests")}>
            Заявки
          </button>
          <button className={page === "sheets" ? "active" : ""} onClick={() => setPage("sheets")}>
            Платежные ведомости
          </button>
          <button className={page === "settings" ? "active" : ""} onClick={() => setPage("settings")}>
            Настройки
          </button>
        </nav>
        <div className="side-foot">
          <div className="health-pill" title={health?.build || ""}>
            <span className={`dot ${healthOk ? "ok" : "bad"}`} />
            {healthOk ? "сервисы OK" : "сервисы…"}
          </div>
        </div>
      </aside>

      <main className="main">
        <header className="top-strip">
          <div className="org-switch">
            <label>Организация</label>
            <select value={orgFilter} onChange={(e) => setOrgFilter(e.target.value)}>
              <option value="all">Все организации</option>
              {orgs.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                </option>
              ))}
            </select>
          </div>
          <div className="strip-stats">
            <div>
              <span className="muted">Открытые</span>
              <strong>{dash?.open_requests.count ?? 0}</strong>
            </div>
            <div>
              <span className="muted">К оплате</span>
              <strong>{formatMoney(dash?.open_requests.sum)}</strong>
            </div>
          </div>
        </header>

        {dash && dash.accounts.length > 0 && (
          <section className="accounts-strip">
            <div className="table-wrap">
              <table className="accounts">
                <thead>
                  <tr>
                    <th>Организация</th>
                    <th>Счёт для оплаты</th>
                    <th>Остаток</th>
                    <th>Сумма заявок (сегодня)</th>
                    <th>Остаток после оплат</th>
                  </tr>
                </thead>
                <tbody>
                  {dash.accounts.map((a) => (
                    <tr key={a.account_id}>
                      <td>
                        <span className="org-dot" style={{ background: a.organization_color }} />
                        {a.organization_name}
                      </td>
                      <td>
                        {a.bank_name || a.label}
                        <div className="muted tiny">{a.account_number}</div>
                      </td>
                      <td className="amount">{formatMoney(a.balance)}</td>
                      <td className="amount">{formatMoney(a.today_requests)}</td>
                      <td className="amount">{formatMoney(a.after_payments)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {error && (
          <div className="error-banner" role="alert">
            <div className="error-banner__text">
              <strong>Ошибка API</strong>
              <span>{error}</span>
              {/нет связи|failed to fetch|туннел/i.test(error) && (
                <span className="muted tiny">
                  LAN UI: <a href={LAN_UI_HINT}>{LAN_UI_HINT}</a>
                  {getApiBase() ? (
                    <>
                      {" "}
                      · текущий apiBase: <code>{getApiBase()}</code>
                    </>
                  ) : null}
                </span>
              )}
            </div>
            <div className="error-banner__actions">
              <button className="btn btn-primary" type="button" onClick={() => retryLastUpload()}>
                Повторить
              </button>
              <button className="btn btn-ghost" type="button" onClick={() => setError(null)}>
                закрыть
              </button>
            </div>
          </div>
        )}

        {page === "review" && (
          <section className="panel">
            <div className="review-head">
              <h2>Проверка распознавания (HITL)</h2>
              {reviewQueue.length > 0 && (
                <div className="review-nav">
                  <button
                    className="btn btn-ghost"
                    disabled={loading || reviewIndex <= 0}
                    onClick={() => void goReviewNav(-1)}
                  >
                    ← Пред
                  </button>
                  <span className="muted">
                    {reviewIndex + 1} / {reviewQueue.length}
                  </span>
                  <button
                    className="btn btn-ghost"
                    disabled={loading || reviewIndex >= reviewQueue.length - 1}
                    onClick={() => void goReviewNav(1)}
                  >
                    След →
                  </button>
                </div>
              )}
            </div>
            {!result && (
              <p className="muted">Ожидание результата OCR/LLM… обновится автоматически.</p>
            )}
            {result && (
              <>
                <div className="meta-row">
                  <span className={`chip ${result.confidence?.needs_hitl ? "warn" : "ok"}`}>
                    уверенность {Math.round((result.confidence?.score || 0) * 100)}%
                    {result.confidence?.needs_hitl ? " · нужна проверка" : " · можно утвердить"}
                  </span>
                  <span className="chip accent">{result.mode || "pipeline"}</span>
                  {jobId && <span className="chip">job {jobId.slice(0, 8)}</span>}
                </div>
                <div className="grid-fields">
                  {EDITABLE_KEYS.map((key) => (
                    <div className={`field ${checks[key] === false ? "bad" : ""}`} key={key}>
                      <label htmlFor={key}>{FIELD_LABELS[key] || key}</label>
                      {key === "subject" ? (
                        <textarea
                          id={key}
                          rows={2}
                          value={String(fields[key] ?? "")}
                          onChange={(e) => setFields((f) => ({ ...f, [key]: e.target.value }))}
                        />
                      ) : (
                        <input
                          id={key}
                          value={String(fields[key] ?? "")}
                          onChange={(e) => setFields((f) => ({ ...f, [key]: e.target.value }))}
                        />
                      )}
                    </div>
                  ))}
                </div>
                {result.ocr_text_preview && <div className="ocr-box">{result.ocr_text_preview}</div>}
              </>
            )}
            <div className="actions">
              <button className="btn btn-primary" disabled={loading || !result} onClick={() => void onConfirmOcr()}>
                Подтвердить → след.
              </button>
              <button className="btn btn-danger" disabled={loading || !jobId} onClick={() => void onRejectOcr()}>
                Отклонить → след.
              </button>
              <button className="btn btn-ghost" onClick={() => setPage("requests")}>
                К заявкам
              </button>
            </div>
          </section>
        )}

        {page === "requests" && (
          <>
            <section className="panel toolbar-panel">
              <div className="toolbar">
                <button className="btn btn-primary" onClick={openCreate}>
                  Создать заявку
                </button>
                <button
                  className="btn btn-accent"
                  disabled={loading || sendCount === 0}
                  onClick={() => void createSheet()}
                  title={
                    sendCount === 0
                      ? "Отметьте заявки галочкой в колонке «На оплату»"
                      : `Сформировать ведомость из ${sendCount} заявок с «На оплату»`
                  }
                >
                  Создать платёжную ведомость ({sendCount})
                </button>
              </div>
              <div
                className={`dropzone compact ${drag ? "drag" : ""}`}
                onDragOver={(e) => {
                  e.preventDefault();
                  setDrag(true);
                }}
                onDragLeave={() => setDrag(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDrag(false);
                  void onFiles(e.dataTransfer.files);
                }}
                onClick={() => document.getElementById("file-input")?.click()}
              >
                <strong>
                  {loading
                    ? "Загрузка файлов…"
                    : "PDF / сканы: несколько файлов или drag-and-drop"}
                </strong>
                <span className="muted tiny">
                  Прогресс: загрузка (байты) → OCR → LLM → HITL. Заявки создаются сразу.
                </span>
                <input
                  id="file-input"
                  type="file"
                  accept={ACCEPT_FILES}
                  multiple
                  hidden
                  onChange={(e) => {
                    void onFiles(e.target.files);
                    e.target.value = "";
                  }}
                />
              </div>
              {uploadItems.length > 0 && (
                <UploadProgressPanel
                  items={uploadItems}
                  onClear={() => {
                    setUploadItems([]);
                    setUploadNote(null);
                  }}
                />
              )}
              {uploadNote && <p className="upload-note">{uploadNote}</p>}
              <div className="filters">
                <input
                  placeholder="Поиск"
                  value={filters.q}
                  onChange={(e) => setFilters((f) => ({ ...f, q: e.target.value }))}
                />
                <select
                  value={filters.status}
                  onChange={(e) => setFilters((f) => ({ ...f, status: e.target.value }))}
                >
                  <option value="">Все статусы</option>
                  {["draft", "needs_review", "approved", "to_pay", "paid", "rejected"].map((s) => (
                    <option key={s} value={s}>
                      {statusLabel(s)}
                    </option>
                  ))}
                </select>
                <input
                  placeholder="Заявитель"
                  value={filters.applicant}
                  onChange={(e) => setFilters((f) => ({ ...f, applicant: e.target.value }))}
                />
                <input
                  placeholder="Контрагент"
                  value={filters.counterparty}
                  onChange={(e) => setFilters((f) => ({ ...f, counterparty: e.target.value }))}
                />
                <input
                  type="date"
                  value={filters.pay_by_from}
                  onChange={(e) => setFilters((f) => ({ ...f, pay_by_from: e.target.value }))}
                  title="Оплатить до с"
                />
                <input
                  type="date"
                  value={filters.pay_by_to}
                  onChange={(e) => setFilters((f) => ({ ...f, pay_by_to: e.target.value }))}
                  title="Оплатить до по"
                />
                <label className="check">
                  <input
                    type="checkbox"
                    checked={filters.send_only}
                    onChange={(e) => setFilters((f) => ({ ...f, send_only: e.target.checked }))}
                  />
                  На оплату
                </label>
              </div>
            </section>

            {jobs.some((j) => ACTIVE_JOB.has(j.status)) && (
              <section className="panel">
                <div className="review-head">
                  <h2>Очередь распознавания</h2>
                  <div className="actions tight">
                    <button
                      className="btn btn-primary"
                      disabled={loading || selectedJobIds.size === 0}
                      onClick={() => void bulkConfirmSafe()}
                      title="Только high-confidence без needs_hitl"
                    >
                      Пакетно подтвердить (safe)
                    </button>
                    <button
                      className="btn btn-danger"
                      disabled={loading || selectedJobIds.size === 0}
                      onClick={() => void bulkRejectSelected()}
                    >
                      Пакетно отклонить
                    </button>
                    {reviewQueue.length > 0 && (
                      <button
                        className="btn btn-accent has-tip"
                        onClick={() => void openJobReview(reviewQueue[0].id, reviewQueue)}
                        title="Очередь документов после OCR/LLM для ручной проверки (HITL): открыть, поправить поля, подтвердить или отклонить"
                        data-tooltip="Очередь документов после OCR/LLM для ручной проверки (HITL): открыть, поправить поля, подтвердить или отклонить"
                        aria-label={`HITL очередь: ${reviewQueue.length} документов на ручную проверку`}
                      >
                        HITL очередь ({reviewQueue.length})
                      </button>
                    )}
                  </div>
                </div>
                <div className="table-wrap">
                  <table className="jobs">
                    <thead>
                      <tr>
                        <th />
                        <th>Файл</th>
                        <th>Статус</th>
                        <th>Увер.</th>
                        <th>HITL</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {jobs
                        .filter((j) => ACTIVE_JOB.has(j.status))
                        .slice(0, 25)
                        .map((j) => (
                          <tr key={j.id}>
                            <td>
                              <input
                                type="checkbox"
                                checked={selectedJobIds.has(j.id)}
                                onChange={() => toggleJobSelect(j.id)}
                                disabled={["uploaded", "processing", "queued"].includes(j.status)}
                              />
                            </td>
                            <td>
                              <div>{j.filename}</div>
                              <div className="muted tiny">{j.id.slice(0, 8)}</div>
                            </td>
                            <td>
                              <span
                                className={`chip ${
                                  j.status === "error"
                                    ? "bad"
                                    : j.status === "needs_hitl" || j.status === "processing" || j.status === "uploaded"
                                      ? "warn"
                                      : "ok"
                                }`}
                              >
                                {statusLabel(j.status)}
                              </span>
                            </td>
                            <td>
                              {j.confidence_score != null
                                ? `${Math.round(j.confidence_score * 100)}%`
                                : j.result?.confidence?.score != null
                                  ? `${Math.round(j.result.confidence.score * 100)}%`
                                  : "—"}
                            </td>
                            <td>{j.hitl_required || j.status === "needs_hitl" ? "да" : "нет"}</td>
                            <td>
                              {(j.status === "needs_hitl" || j.status === "done" || j.status === "error") && (
                                <button
                                  className="linkish"
                                  onClick={() => void openJobReview(j.id, reviewQueue)}
                                >
                                  Открыть
                                </button>
                              )}
                            </td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </div>
              </section>
            )}

            <section className="panel">
              <h2>Заявки</h2>
              <p className="hint-line muted">
                Галочка в колонке «На оплату» — отбор для платёжной ведомости. Затем «Создать платёжную ведомость» или раздел
                «Платежные ведомости».
              </p>
              <div className="table-wrap">
                <table className="requests">
                  <thead>
                    <tr>
                      <th className="col-send" title="Отметить заявку для включения в платёжную ведомость">
                        На оплату
                      </th>
                      <th>№</th>
                      <th>Организация</th>
                      <th>Заявитель</th>
                      <th>Предмет</th>
                      <th>Статья</th>
                      <th>Контрагент</th>
                      <th>№ счёта</th>
                      <th>Оплатить до</th>
                      <th>Сумма</th>
                      <th>Счёт оплаты</th>
                      <th>Статус</th>
                      <th>Оплачено</th>
                    </tr>
                  </thead>
                  <tbody>
                    {requests.map((r) => (
                      <tr
                        key={r.id}
                        className={rowHighlightClass(r)}
                        style={r.org_color ? { boxShadow: `inset 3px 0 0 ${r.org_color}` } : undefined}
                        onDoubleClick={() => openEdit(r)}
                        title="Двойной клик — редактировать"
                      >
                        <td className="col-send">
                          <input
                            type="checkbox"
                            aria-label={`На оплату: ${r.number}`}
                            checked={!!r.send_to_payment}
                            onChange={() => void toggleSend(r)}
                          />
                        </td>
                        <td>
                          <button className="linkish" onClick={() => openEdit(r)}>
                            {r.number}
                          </button>
                        </td>
                        <td>{r.organization_name || "—"}</td>
                        <td>{r.applicant || "—"}</td>
                        <td>{r.subject || "—"}</td>
                        <td>{r.cost_article_code || r.cost_article_title || "—"}</td>
                        <td>{r.counterparty_name || "—"}</td>
                        <td>{r.invoice_number || "—"}</td>
                        <td>{r.pay_by || "—"}</td>
                        <td className="amount">{formatMoney(r.amount)}</td>
                        <td className="tiny">{r.pay_from_label || "—"}</td>
                        <td>
                          <span className={`status-badge ${r.status}`}>{statusLabel(r.status)}</span>
                        </td>
                        <td>
                          <input type="checkbox" checked={!!r.paid} onChange={() => void togglePaid(r)} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {requests.length === 0 && <p className="loading">Нет заявок по фильтру.</p>}
              </div>
              <p className="legend">
                <span className="swatch today" /> сегодня · <span className="swatch overdue" /> просрочено ·{" "}
                <span className="swatch paid" /> оплачено · цвет слева — организация
              </p>
            </section>
          </>
        )}

        {page === "sheets" && (
          <section className="panel">
            <div className="toolbar">
              <h2 style={{ margin: 0, flex: 1 }}>Платежные ведомости</h2>
              <button type="button" className="btn btn-ghost" onClick={() => setPage("requests")}>
                Открыть заявки
              </button>
              <button
                className="btn btn-accent"
                disabled={loading || sendCount === 0}
                onClick={() => void createSheet()}
                title={
                  sendCount === 0
                    ? "Сначала отметьте заявки галочкой «На оплату» в разделе Заявки"
                    : `В ведомость войдут ${sendCount} заявок с «На оплату»`
                }
              >
                {sendCount === 0
                  ? "Сформировать — нет отмеченных заявок"
                  : `Сформировать из отмеченных на оплату (${sendCount})`}
              </button>
            </div>
            <div className={`sheets-howto${sendCount === 0 ? " sheets-howto--warn" : ""}`}>
              <strong>Отбор не на этой странице.</strong> Галочки «На оплату» стоят в разделе{" "}
              <button type="button" className="linkish" onClick={() => setPage("requests")}>
                Заявки
              </button>
              {sendCount === 0 ? (
                <>
                  {" "}
                  — отметьте нужные строки, затем вернитесь сюда и нажмите «Сформировать».
                </>
              ) : (
                <>
                  {" "}
                  · сейчас отмечено: <strong>{sendCount}</strong> (не оплаченные). Здесь только список уже
                  созданных ведомостей.
                </>
              )}
            </div>
            <div className="table-wrap" style={{ marginTop: "1rem" }}>
              <table className="requests">
                <thead>
                  <tr>
                    <th>№</th>
                    <th>Название</th>
                    <th>Организация</th>
                    <th>Дата</th>
                    <th>Сумма</th>
                    <th>PDF</th>
                  </tr>
                </thead>
                <tbody>
                  {sheets.map((s) => (
                    <tr key={s.id}>
                      <td>{s.number}</td>
                      <td>
                        <button
                          className="linkish"
                          onClick={() => void api.getSheet(s.id).then(setSelectedSheet)}
                        >
                          {s.title}
                        </button>
                      </td>
                      <td>{s.organization_name || "—"}</td>
                      <td>{s.sheet_date || "—"}</td>
                      <td className="amount">{formatMoney(s.total_amount)}</td>
                      <td>
                        {s.pdf_url ? (
                          <a href={api.sheetPdfUrl(s.id)} target="_blank" rel="noreferrer">
                            скачать PDF
                          </a>
                        ) : (
                          "—"
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {sheets.length === 0 && (
                <div className="empty-state">
                  <p>Ведомостей пока нет.</p>
                  <p className="muted">
                    Чтобы создать первую: откройте{" "}
                    <button type="button" className="linkish" onClick={() => setPage("requests")}>
                      Заявки
                    </button>
                    , поставьте галочки в колонке «На оплату», затем нажмите «Сформировать» выше.
                  </p>
                </div>
              )}
            </div>
            {selectedSheet && (
              <div className="sheet-detail">
                <h3>
                  Ведомость №{selectedSheet.number} · {selectedSheet.title}
                </h3>
                <ul>
                  {(selectedSheet.items || []).map((it) => (
                    <li key={it.id}>
                      #{it.request_number} · {it.counterparty_name} · {formatMoney(it.amount)} ·{" "}
                      {it.subject}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </section>
        )}

        {page === "settings" && (
          <section className="panel">
            <div className="tabs">
              {(
                [
                  ["orgs", "Организации"],
                  ["accounts", "Счета"],
                  ["counterparties", "Контрагенты"],
                  ["articles", "Статьи затрат"],
                  ["access", "Доступ"],
                ] as const
              ).map(([id, label]) => (
                <button
                  key={id}
                  className={settingsTab === id ? "active" : ""}
                  onClick={() => setSettingsTab(id)}
                >
                  {label}
                </button>
              ))}
            </div>

            {settingsTab === "orgs" && (
              <OrgSettings orgs={orgs} onChange={() => void refresh()} setError={setError} />
            )}
            {settingsTab === "accounts" && (
              <AccountSettings
                orgs={orgs}
                accounts={accounts}
                onChange={() => void refresh()}
                setError={setError}
              />
            )}
            {settingsTab === "counterparties" && (
              <CpSettings items={counterparties} onChange={() => void refresh()} setError={setError} />
            )}
            {settingsTab === "articles" && (
              <ArticleSettings items={articles} onChange={() => void refresh()} setError={setError} />
            )}
            {settingsTab === "access" && (
              <div className="settings-form">
                <p className="muted">
                  Для публичного деплоя задайте ACCESS_TOKEN на сервере и введите его здесь. В LAN можно
                  оставить пустым.
                </p>
                <label>Токен доступа</label>
                <input value={tokenDraft} onChange={(e) => setTokenDraft(e.target.value)} />
                <div className="actions">
                  <button
                    className="btn btn-primary"
                    onClick={() => {
                      setAccessToken(tokenDraft.trim());
                      void refresh();
                    }}
                  >
                    Сохранить в браузере
                  </button>
                </div>
                <p className="muted tiny">Роли v1: admin / operator (мягкие, UI общий).</p>
              </div>
            )}
          </section>
        )}
      </main>

      {modal && (
        <div className="modal-backdrop" onClick={() => setModal(null)}>
          <form className="modal" onClick={(e) => e.stopPropagation()} onSubmit={(e) => void saveRequest(e)}>
            <h2>{modal === "create" ? "Новая заявка" : `Заявка №${form.number || ""}`}</h2>
            <div className="grid-fields">
              <div className="field">
                <label>Организация</label>
                <select
                  value={String(form.organization_id || "")}
                  onChange={(e) => {
                    const o = orgs.find((x) => x.id === e.target.value);
                    setForm((f) => ({
                      ...f,
                      organization_id: e.target.value,
                      organization_name: o?.name || "",
                      pay_from_account_id: "",
                    }));
                  }}
                >
                  <option value="">—</option>
                  {orgs.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Заявитель</label>
                <input
                  value={String(form.applicant || "")}
                  onChange={(e) => setForm((f) => ({ ...f, applicant: e.target.value }))}
                />
              </div>
              <div className="field full">
                <label>Предмет счёта</label>
                <input
                  value={String(form.subject || "")}
                  onChange={(e) => setForm((f) => ({ ...f, subject: e.target.value }))}
                />
              </div>
              <div className="field">
                <label>Статья затрат</label>
                <select
                  value={String(form.cost_article_id || "")}
                  onChange={(e) => {
                    const a = articles.find((x) => x.id === e.target.value);
                    setForm((f) => ({
                      ...f,
                      cost_article_id: e.target.value,
                      cost_article_code: a?.code,
                      cost_article_title: a?.title,
                    }));
                  }}
                >
                  <option value="">—</option>
                  {articles.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.code}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Контрагент</label>
                <input
                  list="cp-list"
                  value={String(form.counterparty_name || "")}
                  onChange={(e) => setForm((f) => ({ ...f, counterparty_name: e.target.value }))}
                />
                <datalist id="cp-list">
                  {counterparties.map((c) => (
                    <option key={c.id} value={c.name} />
                  ))}
                </datalist>
              </div>
              <div className="field">
                <label>№ счёта</label>
                <input
                  value={String(form.invoice_number || "")}
                  onChange={(e) => setForm((f) => ({ ...f, invoice_number: e.target.value }))}
                />
              </div>
              <div className="field">
                <label>Дата счёта</label>
                <input
                  type="date"
                  value={String(form.invoice_date || "").slice(0, 10)}
                  onChange={(e) => setForm((f) => ({ ...f, invoice_date: e.target.value }))}
                />
              </div>
              <div className="field">
                <label>Оплатить до</label>
                <input
                  type="date"
                  value={String(form.pay_by || "").slice(0, 10)}
                  onChange={(e) => setForm((f) => ({ ...f, pay_by: e.target.value }))}
                />
              </div>
              <div className="field">
                <label>Сумма</label>
                <input
                  type="number"
                  step="0.01"
                  value={form.amount ?? ""}
                  onChange={(e) =>
                    setForm((f) => ({
                      ...f,
                      amount: e.target.value === "" ? undefined : Number(e.target.value),
                    }))
                  }
                />
              </div>
              <div className="field">
                <label>Счёт для оплаты</label>
                <select
                  value={String(form.pay_from_account_id || "")}
                  onChange={(e) => {
                    const a = orgAccounts.find((x) => x.id === e.target.value);
                    setForm((f) => ({
                      ...f,
                      pay_from_account_id: e.target.value,
                      pay_from_label: a
                        ? `${a.bank_name || a.label} ${a.account_number}`
                        : "",
                    }));
                  }}
                >
                  <option value="">—</option>
                  {orgAccounts.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.bank_name || a.label} · {a.account_number}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Статус</label>
                <select
                  value={String(form.status || "draft")}
                  onChange={(e) => setForm((f) => ({ ...f, status: e.target.value }))}
                >
                  {["draft", "needs_review", "approved", "to_pay", "paid", "rejected"].map((s) => (
                    <option key={s} value={s}>
                      {statusLabel(s)}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field checks-row">
                <label className="check">
                  <input
                    type="checkbox"
                    checked={!!form.send_to_payment}
                    onChange={(e) => setForm((f) => ({ ...f, send_to_payment: e.target.checked }))}
                  />
                  Передать на оплату
                </label>
                <label className="check">
                  <input
                    type="checkbox"
                    checked={!!form.approved}
                    onChange={(e) => setForm((f) => ({ ...f, approved: e.target.checked }))}
                  />
                  Утверждено
                </label>
                <label className="check">
                  <input
                    type="checkbox"
                    checked={!!form.paid}
                    onChange={(e) => setForm((f) => ({ ...f, paid: e.target.checked }))}
                  />
                  Оплачено
                </label>
                <label className="check">
                  <input
                    type="checkbox"
                    checked={!!form.is_template}
                    onChange={(e) => setForm((f) => ({ ...f, is_template: e.target.checked }))}
                  />
                  Шаблон
                </label>
              </div>
            </div>
            {modal === "create" && (
              <div
                className="dropzone compact"
                style={{ marginTop: "0.75rem" }}
                onClick={() => document.getElementById("modal-file")?.click()}
              >
                <strong>Или закинуть PDF/сканы сюда (можно несколько)</strong>
                <input
                  id="modal-file"
                  type="file"
                  accept={ACCEPT_FILES}
                  multiple
                  hidden
                  onChange={(e) => {
                    setModal(null);
                    void onFiles(e.target.files);
                    e.target.value = "";
                  }}
                />
              </div>
            )}
            <div className="actions">
              <button className="btn btn-primary" type="submit" disabled={loading}>
                Сохранить
              </button>
              <button className="btn btn-ghost" type="button" onClick={() => setModal(null)}>
                Отмена
              </button>
              {editId && (
                <button
                  className="btn btn-danger"
                  type="button"
                  onClick={() =>
                    void (async () => {
                      if (!confirm("Удалить заявку?")) return;
                      await api.deleteRequest(editId);
                      setModal(null);
                      await refresh();
                    })()
                  }
                >
                  Удалить
                </button>
              )}
            </div>
          </form>
        </div>
      )}
    </div>
  );
}

function stageRank(stage: UploadTrackStage): number {
  const order: UploadTrackStage[] = [
    "queued",
    "uploading",
    "uploaded",
    "ocr",
    "llm",
    "needs_hitl",
    "done",
  ];
  if (stage === "error") return -1;
  const i = order.indexOf(stage);
  return i >= 0 ? i : 0;
}

function UploadProgressPanel({
  items,
  onClear,
}: {
  items: LocalUploadItem[];
  onClear: () => void;
}) {
  const finished = items.filter((it) =>
    ["done", "needs_hitl", "error"].includes(it.stage)
  ).length;
  const okDone = items.filter((it) => ["done", "needs_hitl"].includes(it.stage)).length;
  const pct = items.length ? Math.round((finished / items.length) * 100) : 0;
  const allSettled = finished === items.length && items.length > 0;

  return (
    <div className="upload-progress">
      <div className="upload-progress__head">
        <strong>
          Пакет: {finished}/{items.length} готово
          {okDone > 0 ? ` · OK ${okDone}` : ""}
        </strong>
        {allSettled && (
          <button className="btn btn-ghost" type="button" onClick={onClear}>
            очистить
          </button>
        )}
      </div>
      <div className="upload-progress__bar" aria-hidden>
        <span style={{ width: `${pct}%` }} />
      </div>
      <ul className="upload-progress__list">
        {items.map((it) => {
          const rank = stageRank(it.stage);
          const finalStep: UploadTrackStage =
            it.stage === "needs_hitl" ? "needs_hitl" : it.stage === "error" ? "error" : "done";
          const displaySteps: UploadTrackStage[] = [
            "queued",
            "uploading",
            "uploaded",
            "ocr",
            "llm",
            finalStep === "error" ? "error" : finalStep,
          ];
          return (
            <li key={it.key} className="upload-progress__row">
              <div className="upload-progress__meta">
                <strong>{it.filename}</strong>
                <span className="muted tiny">{formatBytes(it.size)}</span>
                <span
                  className={`chip ${
                    it.stage === "error"
                      ? "bad"
                      : ["needs_hitl", "uploading", "ocr", "llm", "uploaded", "queued"].includes(it.stage)
                        ? "warn"
                        : it.stage === "done"
                          ? "ok"
                          : "accent"
                  }`}
                >
                  {statusLabel(it.stage)}
                  {it.stage === "uploading" ? ` ${it.uploadPct}%` : ""}
                </span>
              </div>
              {it.error && <span className="muted tiny">{it.error}</span>}
              {it.stage === "uploading" && (
                <div className="upload-progress__filebar" aria-hidden>
                  <span style={{ width: `${it.uploadPct}%` }} />
                </div>
              )}
              <div className="upload-progress__steps">
                {displaySteps.map((step) => {
                  let cls = "upload-progress__step";
                  if (it.stage === "error" && (step === "error" || step === it.stage)) {
                    cls += " is-error";
                  } else if (step === it.stage) {
                    cls += " is-active";
                  } else if (
                    stageRank(step) < rank ||
                    (["done", "needs_hitl"].includes(it.stage) &&
                      ["queued", "uploading", "uploaded", "ocr", "llm"].includes(step))
                  ) {
                    cls += " is-done";
                  }
                  return (
                    <span key={`${it.key}-${step}`} className={cls}>
                      {statusLabel(step)}
                    </span>
                  );
                })}
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function OrgSettings({
  orgs,
  onChange,
  setError,
}: {
  orgs: Org[];
  onChange: () => void;
  setError: (s: string | null) => void;
}) {
  const [form, setForm] = useState({
    name: "",
    color: "#0D7377",
    director_name: "",
    finance_director_name: "",
  });
  return (
    <div className="settings-block">
      <form
        className="settings-form"
        onSubmit={(e) => {
          e.preventDefault();
          void api
            .createOrg(form)
            .then(() => {
              setForm({ name: "", color: "#0D7377", director_name: "", finance_director_name: "" });
              onChange();
            })
            .catch((err) => setError(String(err.message || err)));
        }}
      >
        <h3>Новая организация</h3>
        <input
          placeholder="Название"
          required
          value={form.name}
          onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
        />
        <input
          type="color"
          value={form.color}
          onChange={(e) => setForm((f) => ({ ...f, color: e.target.value }))}
        />
        <input
          placeholder="Ген. директор"
          value={form.director_name}
          onChange={(e) => setForm((f) => ({ ...f, director_name: e.target.value }))}
        />
        <input
          placeholder="Фин. директор"
          value={form.finance_director_name}
          onChange={(e) => setForm((f) => ({ ...f, finance_director_name: e.target.value }))}
        />
        <button className="btn btn-primary" type="submit">
          Создать
        </button>
      </form>
      <ul className="settings-list">
        {orgs.map((o) => (
          <li key={o.id}>
            <span className="org-dot" style={{ background: o.color || "#666" }} />
            {o.name}
          </li>
        ))}
      </ul>
    </div>
  );
}

function AccountSettings({
  orgs,
  accounts,
  onChange,
  setError,
}: {
  orgs: Org[];
  accounts: BankAccount[];
  onChange: () => void;
  setError: (s: string | null) => void;
}) {
  const [form, setForm] = useState({
    organization_id: orgs[0]?.id || "",
    label: "",
    account_number: "",
    bank_name: "",
    bic: "",
    balance: 0,
  });
  return (
    <div className="settings-block">
      <form
        className="settings-form"
        onSubmit={(e) => {
          e.preventDefault();
          void api
            .createAccount(form)
            .then(() => {
              setForm((f) => ({ ...f, label: "", account_number: "", bank_name: "", bic: "", balance: 0 }));
              onChange();
            })
            .catch((err) => setError(String(err.message || err)));
        }}
      >
        <h3>Новый счёт</h3>
        <select
          value={form.organization_id}
          onChange={(e) => setForm((f) => ({ ...f, organization_id: e.target.value }))}
          required
        >
          {orgs.map((o) => (
            <option key={o.id} value={o.id}>
              {o.name}
            </option>
          ))}
        </select>
        <input
          placeholder="Метка"
          required
          value={form.label}
          onChange={(e) => setForm((f) => ({ ...f, label: e.target.value }))}
        />
        <input
          placeholder="Банк"
          value={form.bank_name}
          onChange={(e) => setForm((f) => ({ ...f, bank_name: e.target.value }))}
        />
        <input
          placeholder="Номер счёта"
          required
          value={form.account_number}
          onChange={(e) => setForm((f) => ({ ...f, account_number: e.target.value }))}
        />
        <input
          placeholder="БИК"
          value={form.bic}
          onChange={(e) => setForm((f) => ({ ...f, bic: e.target.value }))}
        />
        <input
          type="number"
          step="0.01"
          placeholder="Остаток"
          value={form.balance}
          onChange={(e) => setForm((f) => ({ ...f, balance: Number(e.target.value) }))}
        />
        <button className="btn btn-primary" type="submit">
          Создать
        </button>
      </form>
      <ul className="settings-list">
        {accounts.map((a) => (
          <li key={a.id}>
            {a.label} · {a.account_number} · {formatMoney(a.balance)}
            <button
              className="linkish"
              onClick={() => {
                const bal = prompt("Новый остаток", String(a.balance));
                if (bal == null) return;
                void api
                  .updateAccount(a.id, { balance: Number(bal) })
                  .then(onChange)
                  .catch((err) => setError(String(err.message || err)));
              }}
            >
              изменить остаток
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function CpSettings({
  items,
  onChange,
  setError,
}: {
  items: Counterparty[];
  onChange: () => void;
  setError: (s: string | null) => void;
}) {
  const [form, setForm] = useState({ name: "", inn: "" });
  return (
    <div className="settings-block">
      <form
        className="settings-form"
        onSubmit={(e) => {
          e.preventDefault();
          void api
            .createCounterparty(form)
            .then(() => {
              setForm({ name: "", inn: "" });
              onChange();
            })
            .catch((err) => setError(String(err.message || err)));
        }}
      >
        <h3>Новый контрагент</h3>
        <input
          placeholder="Название"
          required
          value={form.name}
          onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
        />
        <input
          placeholder="ИНН"
          value={form.inn}
          onChange={(e) => setForm((f) => ({ ...f, inn: e.target.value }))}
        />
        <button className="btn btn-primary" type="submit">
          Создать
        </button>
      </form>
      <ul className="settings-list">
        {items.map((c) => (
          <li key={c.id}>
            {c.name} {c.inn ? `· ИНН ${c.inn}` : ""}
          </li>
        ))}
      </ul>
    </div>
  );
}

function ArticleSettings({
  items,
  onChange,
  setError,
}: {
  items: Article[];
  onChange: () => void;
  setError: (s: string | null) => void;
}) {
  const [form, setForm] = useState({ code: "", title: "" });
  return (
    <div className="settings-block">
      <form
        className="settings-form"
        onSubmit={(e) => {
          e.preventDefault();
          void api
            .createArticle({ code: form.code, title: form.title || form.code })
            .then(() => {
              setForm({ code: "", title: "" });
              onChange();
            })
            .catch((err) => setError(String(err.message || err)));
        }}
      >
        <h3>Новая статья</h3>
        <input
          placeholder="Код"
          required
          value={form.code}
          onChange={(e) => setForm((f) => ({ ...f, code: e.target.value }))}
        />
        <input
          placeholder="Название"
          value={form.title}
          onChange={(e) => setForm((f) => ({ ...f, title: e.target.value }))}
        />
        <button className="btn btn-primary" type="submit">
          Создать
        </button>
      </form>
      <ul className="settings-list">
        {items.map((a) => (
          <li key={a.id}>
            {a.code} — {a.title}
          </li>
        ))}
      </ul>
    </div>
  );
}
