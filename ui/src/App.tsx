import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import {
  Article,
  BankAccount,
  Counterparty,
  Dashboard,
  EDITABLE_KEYS,
  FIELD_LABELS,
  Fields,
  Health,
  JobResult,
  Org,
  PaymentRequest,
  Sheet,
  api,
  formatMoney,
  getAccessToken,
  rowHighlightClass,
  setAccessToken,
  statusLabel,
  todayISO,
} from "./api";

type Page = "requests" | "sheets" | "settings" | "review";
type SettingsTab = "orgs" | "accounts" | "counterparties" | "articles" | "access";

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
  const [tokenDraft, setTokenDraft] = useState(getAccessToken());
  const [selectedSheet, setSelectedSheet] = useState<Sheet | null>(null);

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
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, [orgFilter, filters]);

  const refreshSheets = useCallback(async () => {
    try {
      const s = await api.listSheets();
      setSheets(s.items);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    void refresh();
    const t = setInterval(() => void refresh(), 30000);
    return () => clearInterval(t);
  }, [refresh]);

  useEffect(() => {
    if (page === "sheets") void refreshSheets();
  }, [page, refreshSheets]);

  const orgAccounts = useMemo(() => {
    if (!form.organization_id) return accounts;
    return accounts.filter((a) => a.organization_id === form.organization_id);
  }, [accounts, form.organization_id]);

  const onFile = async (file: File | null) => {
    if (!file) return;
    setError(null);
    setLoading(true);
    try {
      const res = await api.upload(file);
      setJobId(res.job_id);
      setResult(res.result);
      setFields({ ...emptyFields(), ...(res.result?.fields || {}) });
      setPage("review");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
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
        amount: form.amount === "" || form.amount == null ? null : Number(form.amount),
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

  const onConfirmOcr = async () => {
    if (!jobId) return;
    setLoading(true);
    setError(null);
    try {
      await api.confirmJob(
        jobId,
        fields,
        "UI",
        orgFilter !== "all" ? orgFilter : orgs[0]?.id
      );
      setJobId(null);
      setResult(null);
      setPage("requests");
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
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
          <p className="error-banner">
            {error}
            <button className="btn btn-ghost" style={{ marginLeft: 8 }} onClick={() => setError(null)}>
              закрыть
            </button>
          </p>
        )}

        {page === "review" && result && (
          <section className="panel">
            <h2>Проверка распознавания</h2>
            <div className="meta-row">
              <span className={`chip ${result.confidence?.needs_hitl ? "warn" : "ok"}`}>
                уверенность {Math.round((result.confidence?.score || 0) * 100)}%
              </span>
              <span className="chip accent">{result.mode || "pipeline"}</span>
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
            <div className="actions">
              <button className="btn btn-primary" disabled={loading} onClick={() => void onConfirmOcr()}>
                Подтвердить и создать заявку
              </button>
              <button
                className="btn btn-danger"
                disabled={loading}
                onClick={() =>
                  void (async () => {
                    if (!jobId) return;
                    await api.rejectJob(jobId);
                    setPage("requests");
                    setJobId(null);
                  })()
                }
              >
                Отклонить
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
                <button className="btn btn-accent" disabled={loading || sendCount === 0} onClick={() => void createSheet()}>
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
                  void onFile(e.dataTransfer.files?.[0] || null);
                }}
                onClick={() => document.getElementById("file-input")?.click()}
              >
                <strong>{loading ? "Распознаём…" : "Загрузить PDF / скан → автозаполнение"}</strong>
                <input
                  id="file-input"
                  type="file"
                  accept=".pdf,image/*"
                  hidden
                  onChange={(e) => void onFile(e.target.files?.[0] || null)}
                />
              </div>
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

            <section className="panel">
              <h2>Заявки</h2>
              <div className="table-wrap">
                <table className="requests">
                  <thead>
                    <tr>
                      <th title="Передать на оплату">→</th>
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
                        <td>
                          <input
                            type="checkbox"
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
              <button className="btn btn-accent" disabled={loading || sendCount === 0} onClick={() => void createSheet()}>
                Сформировать из отмеченных ({sendCount})
              </button>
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
              {sheets.length === 0 && <p className="loading">Ведомостей пока нет.</p>}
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
                <strong>Или закинуть PDF сюда для OCR</strong>
                <input
                  id="modal-file"
                  type="file"
                  accept=".pdf,image/*"
                  hidden
                  onChange={(e) => {
                    setModal(null);
                    void onFile(e.target.files?.[0] || null);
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
