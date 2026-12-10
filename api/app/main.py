from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Any

import httpx
from fastapi import BackgroundTasks, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.config import settings
from app.db import get_conn, ping_db
from app.migrate import apply_migrations
from app.pdf_sheet import build_payment_sheet_pdf, merge_pdfs
from app.pipeline.extract import extract_fields
from app.pipeline.validators import field_confidence, normalize_amount
from app.schemas import (
    ArticleIn,
    BankAccountIn,
    BankAccountUpdate,
    CounterpartyIn,
    HitlBulkConfirm,
    HitlBulkReject,
    HitlConfirm,
    HitlReject,
    OrganizationIn,
    RequestCreate,
    RequestUpdate,
    SheetCreate,
    StatusChange,
)

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("kazna.api")

STATUSES = ("draft", "needs_review", "approved", "to_pay", "paid", "rejected")
TRANSITIONS: dict[str, set[str]] = {
    "draft": {"needs_review", "approved", "rejected"},
    "needs_review": {"approved", "draft", "rejected"},
    "approved": {"to_pay", "needs_review", "rejected"},
    "to_pay": {"paid", "approved", "rejected"},
    "paid": set(),
    "rejected": {"draft"},
}

app = FastAPI(title="Казначейство Лайт", version="1.1.0")
_cors = [o.strip() for o in (settings.cors_origins or "").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors or ["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _check_token(x_access_token: str | None = Header(default=None)) -> None:
    expected = (settings.access_token or "").strip()
    if not expected:
        return
    if (x_access_token or "").strip() != expected:
        raise HTTPException(401, "требуется токен доступа")


@app.on_event("startup")
def _startup() -> None:
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
    Path(settings.sheets_dir).mkdir(parents=True, exist_ok=True)
    try:
        apply_migrations()
    except Exception:
        log.exception("migration failed — API всё равно стартует")


def _iso(v: Any) -> Any:
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return v


def _parse_date(v: Any) -> date | None:
    if v is None or v == "":
        return None
    if isinstance(v, date) and not isinstance(v, datetime):
        return v
    s = str(v)[:10]
    try:
        return date.fromisoformat(s)
    except ValueError:
        for fmt in ("%d.%m.%Y", "%d/%m/%Y", "%Y/%m/%d"):
            try:
                return datetime.strptime(str(v)[:10] if len(str(v)) >= 8 else str(v), fmt).date()
            except ValueError:
                continue
    return None


def _row_request(r: dict) -> dict:
    return {
        "id": str(r["id"]),
        "number": r["number"],
        "organization_id": str(r["organization_id"]) if r.get("organization_id") else None,
        "organization_name": r.get("organization_name"),
        "org_color": r.get("org_color"),
        "applicant": r["applicant"],
        "subject": r["subject"],
        "cost_article_id": str(r["cost_article_id"]) if r.get("cost_article_id") else None,
        "cost_article_code": r.get("cost_article_code"),
        "cost_article_title": r.get("cost_article_title"),
        "counterparty_id": str(r["counterparty_id"]) if r.get("counterparty_id") else None,
        "counterparty_name": r.get("counterparty_name"),
        "invoice_number": r.get("invoice_number"),
        "invoice_date": _iso(r.get("invoice_date")),
        "pay_by": _iso(r.get("pay_by")),
        "amount": float(r["amount"]) if r.get("amount") is not None else None,
        "pay_from_account_id": str(r["pay_from_account_id"]) if r.get("pay_from_account_id") else None,
        "pay_from_label": r.get("pay_from_label"),
        "paid": r.get("paid"),
        "paid_at": _iso(r.get("paid_at")),
        "approved": r.get("approved"),
        "is_template": r.get("is_template"),
        "send_to_payment": r.get("send_to_payment"),
        "status": r["status"],
        "source_file": r.get("source_file"),
        "attachment_path": r.get("attachment_path"),
        "ocr_json": r.get("ocr_json"),
        "created_at": _iso(r.get("created_at")),
        "updated_at": _iso(r.get("updated_at")),
    }


def _request_select() -> str:
    return """
        SELECT pr.*, o.color AS org_color
        FROM payment_requests pr
        LEFT JOIN organizations o ON o.id = pr.organization_id
    """


async def _ollama_status() -> dict:
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            r = await client.get(f"{settings.ollama_base_url}/api/tags")
            if r.status_code != 200:
                return {"ok": False, "error": f"status {r.status_code}"}
            models = [m.get("name") for m in r.json().get("models", [])]
            return {
                "ok": True,
                "model_wanted": settings.ollama_model,
                "models": models,
                "model_ready": any(
                    settings.ollama_model in (m or "")
                    or (m or "").startswith(settings.ollama_model.split(":")[0])
                    for m in models
                ),
            }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


async def _ocr_status() -> dict:
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(f"{settings.ocr_base_url.rstrip('/')}/health")
            if r.status_code != 200:
                return {"ok": False, "error": f"status {r.status_code}"}
            return {"ok": True, **r.json()}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


@app.get("/health")
async def health() -> dict:
    db_ok = ping_db()
    ollama = await _ollama_status()
    ocr = await _ocr_status()
    return {
        "ok": db_ok and ocr.get("ok", False),
        "service": settings.app_name,
        "build": settings.build_stamp,
        "store": "postgres" if db_ok else "down",
        "auth_required": bool((settings.access_token or "").strip()),
        "ollama": ollama,
        "ocr": ocr,
    }


@app.get("/")
async def root() -> dict:
    return {
        "service": settings.app_name,
        "health": "/health",
        "docs": "/docs",
        "ui": "http://<host>:3011",
    }


# ── Dashboard / accounts strip ──────────────────────────────────────────────


@app.get("/api/v1/dashboard")
async def dashboard(
    organization_id: str | None = None,
    x_access_token: str | None = Header(default=None),
) -> dict:
    _check_token(x_access_token)
    today = date.today()
    with get_conn() as conn:
        org_q = "SELECT * FROM organizations WHERE is_active IS DISTINCT FROM false"
        org_params: list[Any] = []
        if organization_id:
            org_q += " AND id = %s"
            org_params.append(organization_id)
        org_q += " ORDER BY name"
        orgs = conn.execute(org_q, org_params).fetchall()

        acc_q = """
            SELECT a.*, o.name AS organization_name, o.color AS organization_color
            FROM org_bank_accounts a
            JOIN organizations o ON o.id = a.organization_id
            WHERE a.is_active IS DISTINCT FROM false
              AND o.is_active IS DISTINCT FROM false
        """
        acc_params: list[Any] = []
        if organization_id:
            acc_q += " AND a.organization_id = %s"
            acc_params.append(organization_id)
        acc_q += " ORDER BY o.name, a.label"
        accounts = conn.execute(acc_q, acc_params).fetchall()

        today_rows = conn.execute(
            """
            SELECT pay_from_account_id, COALESCE(SUM(amount), 0) AS total
            FROM payment_requests
            WHERE paid = false
              AND COALESCE(is_template, false) = false
              AND status NOT IN ('rejected', 'paid')
              AND pay_by = %s
            GROUP BY pay_from_account_id
            """,
            (today,),
        ).fetchall()
        today_map = {
            str(r["pay_from_account_id"]): float(r["total"])
            for r in today_rows
            if r["pay_from_account_id"]
        }

        open_sum = conn.execute(
            """
            SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS cnt
            FROM payment_requests
            WHERE paid = false
              AND COALESCE(is_template, false) = false
              AND status NOT IN ('rejected', 'paid')
            """
            + (" AND organization_id = %s" if organization_id else ""),
            ([organization_id] if organization_id else []),
        ).fetchone()

    strip = []
    for a in accounts:
        bal = float(a["balance"] or 0)
        today_amt = today_map.get(str(a["id"]), 0.0)
        strip.append(
            {
                "account_id": str(a["id"]),
                "organization_id": str(a["organization_id"]),
                "organization_name": a["organization_name"],
                "organization_color": a.get("organization_color") or "#666",
                "label": a["label"],
                "bank_name": a.get("bank_name"),
                "account_number": a["account_number"],
                "currency": a.get("currency") or "RUB",
                "balance": bal,
                "today_requests": today_amt,
                "after_payments": bal - today_amt,
            }
        )

    return {
        "today": today.isoformat(),
        "organizations": [
            {
                "id": str(o["id"]),
                "name": o["name"],
                "color": o.get("color") or "#666",
            }
            for o in orgs
        ],
        "accounts": strip,
        "open_requests": {
            "count": int(open_sum["cnt"] if open_sum else 0),
            "sum": float(open_sum["total"] if open_sum else 0),
        },
    }


# ── Dictionaries ────────────────────────────────────────────────────────────


@app.get("/api/v1/organizations")
async def list_orgs(x_access_token: str | None = Header(default=None)) -> dict:
    _check_token(x_access_token)
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM organizations ORDER BY name"
        ).fetchall()
    return {
        "items": [
            {
                "id": str(r["id"]),
                "name": r["name"],
                "color": r.get("color"),
                "inn": r.get("inn"),
                "kpp": r.get("kpp"),
                "director_name": r.get("director_name"),
                "finance_director_name": r.get("finance_director_name"),
                "is_active": r.get("is_active", True),
            }
            for r in rows
        ]
    }


@app.post("/api/v1/organizations")
async def create_org(
    body: OrganizationIn, x_access_token: str | None = Header(default=None)
) -> dict:
    _check_token(x_access_token)
    with get_conn() as conn:
        row = conn.execute(
            """
            INSERT INTO organizations
              (name, color, inn, kpp, director_name, finance_director_name, is_active)
            VALUES (%s,%s,%s,%s,%s,%s,%s)
            RETURNING *
            """,
            (
                body.name,
                body.color,
                body.inn,
                body.kpp,
                body.director_name,
                body.finance_director_name,
                body.is_active,
            ),
        ).fetchone()
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "color": row["color"],
        "inn": row.get("inn"),
        "kpp": row.get("kpp"),
        "director_name": row.get("director_name"),
        "finance_director_name": row.get("finance_director_name"),
        "is_active": row.get("is_active", True),
    }


@app.patch("/api/v1/organizations/{org_id}")
async def update_org(
    org_id: str, body: OrganizationIn, x_access_token: str | None = Header(default=None)
) -> dict:
    _check_token(x_access_token)
    with get_conn() as conn:
        row = conn.execute(
            """
            UPDATE organizations SET
              name=%s, color=%s, inn=%s, kpp=%s,
              director_name=%s, finance_director_name=%s, is_active=%s
            WHERE id=%s RETURNING *
            """,
            (
                body.name,
                body.color,
                body.inn,
                body.kpp,
                body.director_name,
                body.finance_director_name,
                body.is_active,
                org_id,
            ),
        ).fetchone()
    if not row:
        raise HTTPException(404, "organization not found")
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "color": row["color"],
        "inn": row.get("inn"),
        "kpp": row.get("kpp"),
        "director_name": row.get("director_name"),
        "finance_director_name": row.get("finance_director_name"),
        "is_active": row.get("is_active", True),
    }


@app.get("/api/v1/accounts")
async def list_accounts(
    organization_id: str | None = None,
    x_access_token: str | None = Header(default=None),
) -> dict:
    _check_token(x_access_token)
    q = "SELECT * FROM org_bank_accounts WHERE 1=1"
    params: list[Any] = []
    if organization_id:
        q += " AND organization_id = %s"
        params.append(organization_id)
    q += " ORDER BY label"
    with get_conn() as conn:
        rows = conn.execute(q, params).fetchall()
    return {
        "items": [
            {
                "id": str(r["id"]),
                "organization_id": str(r["organization_id"]),
                "label": r["label"],
                "account_number": r["account_number"],
                "bic": r.get("bic"),
                "bank_name": r.get("bank_name"),
                "balance": float(r["balance"] or 0),
                "currency": r.get("currency") or "RUB",
                "corr_account": r.get("corr_account"),
                "is_active": r.get("is_active", True),
            }
            for r in rows
        ]
    }


@app.post("/api/v1/accounts")
async def create_account(
    body: BankAccountIn, x_access_token: str | None = Header(default=None)
) -> dict:
    _check_token(x_access_token)
    with get_conn() as conn:
        row = conn.execute(
            """
            INSERT INTO org_bank_accounts
              (organization_id, label, account_number, bic, bank_name, balance, currency, corr_account, is_active)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *
            """,
            (
                body.organization_id,
                body.label,
                body.account_number,
                body.bic,
                body.bank_name,
                body.balance,
                body.currency,
                body.corr_account,
                body.is_active,
            ),
        ).fetchone()
    return {
        "id": str(row["id"]),
        "organization_id": str(row["organization_id"]),
        "label": row["label"],
        "account_number": row["account_number"],
        "bic": row.get("bic"),
        "bank_name": row.get("bank_name"),
        "balance": float(row["balance"] or 0),
        "currency": row.get("currency") or "RUB",
        "is_active": row.get("is_active", True),
    }


@app.patch("/api/v1/accounts/{account_id}")
async def update_account(
    account_id: str,
    body: BankAccountUpdate,
    x_access_token: str | None = Header(default=None),
) -> dict:
    _check_token(x_access_token)
    data = {k: v for k, v in body.model_dump().items() if v is not None}
    if not data:
        raise HTTPException(400, "no fields")
    sets = [f"{k} = %s" for k in data]
    params = list(data.values()) + [account_id]
    with get_conn() as conn:
        row = conn.execute(
            f"UPDATE org_bank_accounts SET {', '.join(sets)} WHERE id = %s RETURNING *",
            params,
        ).fetchone()
    if not row:
        raise HTTPException(404, "account not found")
    return {
        "id": str(row["id"]),
        "organization_id": str(row["organization_id"]),
        "label": row["label"],
        "account_number": row["account_number"],
        "bic": row.get("bic"),
        "bank_name": row.get("bank_name"),
        "balance": float(row["balance"] or 0),
        "currency": row.get("currency") or "RUB",
        "is_active": row.get("is_active", True),
    }


@app.get("/api/v1/counterparties")
async def list_counterparties(x_access_token: str | None = Header(default=None)) -> dict:
    _check_token(x_access_token)
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM counterparties ORDER BY name"
        ).fetchall()
    return {
        "items": [
            {
                "id": str(r["id"]),
                "name": r["name"],
                "inn": r.get("inn"),
                "kpp": r.get("kpp"),
                "bic": r.get("bic"),
                "account": r.get("account"),
                "bank_name": r.get("bank_name"),
                "notes": r.get("notes"),
                "is_active": r.get("is_active", True),
            }
            for r in rows
        ]
    }


@app.post("/api/v1/counterparties")
async def create_counterparty(
    body: CounterpartyIn, x_access_token: str | None = Header(default=None)
) -> dict:
    _check_token(x_access_token)
    with get_conn() as conn:
        row = conn.execute(
            """
            INSERT INTO counterparties
              (name, inn, kpp, bic, account, bank_name, notes, is_active)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *
            """,
            (
                body.name,
                body.inn,
                body.kpp,
                body.bic,
                body.account,
                body.bank_name,
                body.notes,
                body.is_active,
            ),
        ).fetchone()
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "inn": row.get("inn"),
        "kpp": row.get("kpp"),
        "bic": row.get("bic"),
        "account": row.get("account"),
        "bank_name": row.get("bank_name"),
        "notes": row.get("notes"),
        "is_active": row.get("is_active", True),
    }


@app.patch("/api/v1/counterparties/{cp_id}")
async def update_counterparty(
    cp_id: str, body: CounterpartyIn, x_access_token: str | None = Header(default=None)
) -> dict:
    _check_token(x_access_token)
    with get_conn() as conn:
        row = conn.execute(
            """
            UPDATE counterparties SET
              name=%s, inn=%s, kpp=%s, bic=%s, account=%s,
              bank_name=%s, notes=%s, is_active=%s
            WHERE id=%s RETURNING *
            """,
            (
                body.name,
                body.inn,
                body.kpp,
                body.bic,
                body.account,
                body.bank_name,
                body.notes,
                body.is_active,
                cp_id,
            ),
        ).fetchone()
    if not row:
        raise HTTPException(404, "counterparty not found")
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "inn": row.get("inn"),
        "kpp": row.get("kpp"),
        "bic": row.get("bic"),
        "account": row.get("account"),
        "bank_name": row.get("bank_name"),
        "notes": row.get("notes"),
        "is_active": row.get("is_active", True),
    }


@app.get("/api/v1/articles")
async def list_articles(x_access_token: str | None = Header(default=None)) -> dict:
    _check_token(x_access_token)
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM cost_articles ORDER BY code"
        ).fetchall()
    return {
        "items": [
            {
                "id": str(r["id"]),
                "code": r["code"],
                "title": r["title"],
                "is_active": r.get("is_active", True),
            }
            for r in rows
        ]
    }


@app.post("/api/v1/articles")
async def create_article(
    body: ArticleIn, x_access_token: str | None = Header(default=None)
) -> dict:
    _check_token(x_access_token)
    with get_conn() as conn:
        row = conn.execute(
            """
            INSERT INTO cost_articles (code, title, is_active)
            VALUES (%s,%s,%s)
            ON CONFLICT (code) DO UPDATE SET title = EXCLUDED.title, is_active = EXCLUDED.is_active
            RETURNING *
            """,
            (body.code, body.title, body.is_active),
        ).fetchone()
    return {
        "id": str(row["id"]),
        "code": row["code"],
        "title": row["title"],
        "is_active": row.get("is_active", True),
    }


# ── Documents / OCR (async batch) ───────────────────────────────────────────

_process_sem = asyncio.Semaphore(2)  # параллельно не больше 2 OCR→LLM на CPU


def _job_row(r: dict, *, include_result: bool = True) -> dict:
    result = r.get("result_json") if include_result else None
    conf = None
    hitl_required = True
    if isinstance(result, dict):
        conf = result.get("confidence")
        hitl_required = bool(
            (conf or {}).get("needs_hitl", True)
            or result.get("hitl_required", True)
        )
    elif r.get("status") in ("uploaded", "queued", "processing"):
        hitl_required = True
    return {
        "id": str(r["id"]),
        "filename": r["filename"],
        "status": r["status"],
        "result": result if include_result else None,
        "error": r.get("error"),
        "payment_request_id": str(r["payment_request_id"]) if r.get("payment_request_id") else None,
        "hitl_required": hitl_required,
        "confidence_score": (conf or {}).get("score") if isinstance(conf, dict) else None,
        "created_at": _iso(r.get("created_at")),
        "finished_at": _iso(r.get("finished_at")),
    }


def _create_uploaded_job(
    conn,
    *,
    job_id: uuid.UUID,
    filename: str,
    dest: Path,
    organization_id: str | None = None,
) -> dict:
    """Создаёт job=uploaded + stub-заявку needs_review с флагом HITL."""
    stub_ocr = {
        "hitl_required": True,
        "processing_status": "uploaded",
        "job_id": str(job_id),
        "fields": {},
        "confidence": {"score": 0, "needs_hitl": True, "auto_approve": False},
    }
    org_id, org_name = _resolve_org(conn, organization_id, None)
    req = conn.execute(
        """
        INSERT INTO payment_requests (
          organization_id, organization_name, applicant, subject,
          invoice_number, invoice_date, amount, status,
          source_file, attachment_path, ocr_json,
          approved, is_template, send_to_payment, paid
        ) VALUES (
          %s,%s,%s,%s,
          %s, CURRENT_DATE, NULL, 'needs_review',
          %s,%s,%s::jsonb,
          false, false, false, false
        )
        RETURNING id, number, status
        """,
        (
            org_id,
            org_name,
            "OCR",
            Path(filename).stem[:120] or "Документ",
            "-",
            filename,
            str(dest),
            json.dumps(stub_ocr, ensure_ascii=False),
        ),
    ).fetchone()
    conn.execute(
        """
        INSERT INTO recognition_jobs
          (id, filename, stored_path, status, payment_request_id, result_json)
        VALUES (%s, %s, %s, 'uploaded', %s, %s::jsonb)
        """,
        (
            str(job_id),
            filename,
            str(dest),
            str(req["id"]),
            json.dumps(stub_ocr, ensure_ascii=False),
        ),
    )
    return {
        "job_id": str(job_id),
        "status": "uploaded",
        "request_id": str(req["id"]),
        "request_number": req["number"],
        "hitl_required": True,
        "filename": filename,
    }


async def _process_recognition_job(job_id: str, file_path: str, request_id: str | None) -> None:
    """Фоновая OCR→LLM; обновляет job + связанную заявку."""
    async with _process_sem:
        with get_conn() as conn:
            conn.execute(
                """
                UPDATE recognition_jobs SET status = 'processing', error = NULL
                WHERE id = %s
                """,
                (job_id,),
            )
            if request_id:
                conn.execute(
                    """
                    UPDATE payment_requests
                    SET ocr_json = COALESCE(ocr_json, '{}'::jsonb)
                          || %s::jsonb,
                        updated_at = now()
                    WHERE id = %s
                    """,
                    (
                        json.dumps(
                            {"processing_status": "processing", "hitl_required": True},
                            ensure_ascii=False,
                        ),
                        request_id,
                    ),
                )
        try:
            result = await extract_fields(file_path)
            conf = result.get("confidence") or {}
            needs_hitl = bool(conf.get("needs_hitl", True))
            result["hitl_required"] = needs_hitl
            job_status = "needs_hitl" if needs_hitl else "done"
            fields = result.get("fields") or {}

            with get_conn() as conn:
                conn.execute(
                    """
                    UPDATE recognition_jobs
                    SET status = %s, result_json = %s::jsonb, finished_at = now(), error = NULL
                    WHERE id = %s
                    """,
                    (job_status, json.dumps(result, ensure_ascii=False), job_id),
                )
                if request_id:
                    req_status = "needs_review" if needs_hitl else "approved"
                    conn.execute(
                        """
                        UPDATE payment_requests SET
                          subject = COALESCE(NULLIF(%s, ''), subject),
                          counterparty_name = COALESCE(%s, counterparty_name),
                          invoice_number = COALESCE(NULLIF(%s, ''), invoice_number),
                          invoice_date = COALESCE(%s::date, invoice_date),
                          pay_by = COALESCE(%s::date, pay_by),
                          amount = COALESCE(%s, amount),
                          status = %s,
                          approved = %s,
                          ocr_json = %s::jsonb,
                          updated_at = now()
                        WHERE id = %s
                        """,
                        (
                            fields.get("subject"),
                            fields.get("counterparty_name") or fields.get("payee_name"),
                            fields.get("invoice_number"),
                            _parse_date(fields.get("invoice_date")),
                            _parse_date(fields.get("pay_by")),
                            normalize_amount(fields.get("amount")),
                            req_status,
                            not needs_hitl,
                            json.dumps(
                                {
                                    **result,
                                    "hitl_required": needs_hitl,
                                    "processing_status": job_status,
                                    "job_id": job_id,
                                },
                                ensure_ascii=False,
                            ),
                            request_id,
                        ),
                    )
        except Exception as exc:
            log.exception("async pipeline failed job=%s", job_id)
            with get_conn() as conn:
                conn.execute(
                    """
                    UPDATE recognition_jobs
                    SET status = 'error', error = %s, finished_at = now()
                    WHERE id = %s
                    """,
                    (str(exc), job_id),
                )
                if request_id:
                    conn.execute(
                        """
                        UPDATE payment_requests
                        SET ocr_json = COALESCE(ocr_json, '{}'::jsonb) || %s::jsonb,
                            status = 'needs_review',
                            updated_at = now()
                        WHERE id = %s
                        """,
                        (
                            json.dumps(
                                {
                                    "hitl_required": True,
                                    "processing_status": "error",
                                    "error": str(exc),
                                    "job_id": job_id,
                                },
                                ensure_ascii=False,
                            ),
                            request_id,
                        ),
                    )


async def _enqueue_upload(
    *,
    filename: str,
    content: bytes,
    organization_id: str | None,
    background_tasks: BackgroundTasks,
) -> dict:
    suffix = Path(filename).suffix.lower() or ".bin"
    job_id = uuid.uuid4()
    dest = Path(settings.upload_dir) / f"{job_id}{suffix}"
    dest.write_bytes(content)
    with get_conn() as conn:
        meta = _create_uploaded_job(
            conn,
            job_id=job_id,
            filename=filename,
            dest=dest,
            organization_id=organization_id,
        )
    background_tasks.add_task(
        _process_recognition_job,
        meta["job_id"],
        str(dest),
        meta["request_id"],
    )
    return meta


@app.post("/api/v1/documents/upload")
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    organization_id: str | None = None,
    x_access_token: str | None = Header(default=None),
) -> dict:
    """Загрузка одного файла: сразу uploaded + stub-заявка, OCR в фоне."""
    _check_token(x_access_token)
    if not file.filename:
        raise HTTPException(400, "filename required")
    content = await file.read()
    if not content:
        raise HTTPException(400, "empty file")
    meta = await _enqueue_upload(
        filename=file.filename,
        content=content,
        organization_id=organization_id,
        background_tasks=background_tasks,
    )
    return {**meta, "result": None}


@app.post("/api/v1/documents/upload-batch")
async def upload_documents_batch(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    organization_id: str | None = None,
    x_access_token: str | None = Header(default=None),
) -> dict:
    """Пакетная загрузка PDF/изображений — очередь без блокировки UI."""
    _check_token(x_access_token)
    if not files:
        raise HTTPException(400, "files required")
    if len(files) > 40:
        raise HTTPException(400, "max 40 files per batch")
    items = []
    for f in files:
        if not f.filename:
            continue
        content = await f.read()
        if not content:
            continue
        meta = await _enqueue_upload(
            filename=f.filename,
            content=content,
            organization_id=organization_id,
            background_tasks=background_tasks,
        )
        items.append(meta)
    if not items:
        raise HTTPException(400, "no valid files")
    return {"count": len(items), "items": items, "status": "uploaded"}


@app.get("/api/v1/jobs/{job_id}")
async def get_job(
    job_id: str, x_access_token: str | None = Header(default=None)
) -> dict:
    _check_token(x_access_token)
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT id, filename, status, result_json, error, payment_request_id,
                   created_at, finished_at, stored_path
            FROM recognition_jobs WHERE id = %s
            """,
            (job_id,),
        ).fetchone()
    if not row:
        raise HTTPException(404, "job not found")
    return _job_row(dict(row), include_result=True)


@app.get("/api/v1/jobs")
async def list_jobs(
    limit: int = 50,
    status: str | None = None,
    hitl_only: bool = False,
    include_result: bool = False,
    x_access_token: str | None = Header(default=None),
) -> dict:
    _check_token(x_access_token)
    sql = """
        SELECT id, filename, status, result_json, error, payment_request_id,
               created_at, finished_at
        FROM recognition_jobs
        WHERE 1=1
    """
    params: list[Any] = []
    if status:
        sql += " AND status = %s"
        params.append(status)
    if hitl_only:
        sql += " AND status IN ('needs_hitl', 'uploaded', 'processing', 'queued')"
    sql += " ORDER BY created_at DESC LIMIT %s"
    params.append(min(limit, 200))
    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    return {
        "items": [
            _job_row(dict(r), include_result=include_result or hitl_only) for r in rows
        ]
    }


def _resolve_org(conn, organization_id: str | None, organization_name: str | None) -> tuple[str | None, str | None]:
    if organization_id:
        row = conn.execute(
            "SELECT id, name FROM organizations WHERE id = %s", (organization_id,)
        ).fetchone()
        if row:
            return str(row["id"]), row["name"]
    if organization_name:
        row = conn.execute(
            "SELECT id, name FROM organizations WHERE lower(name) = lower(%s) LIMIT 1",
            (organization_name,),
        ).fetchone()
        if row:
            return str(row["id"]), row["name"]
        return None, organization_name
    row = conn.execute("SELECT id, name FROM organizations ORDER BY created_at LIMIT 1").fetchone()
    if row:
        return str(row["id"]), row["name"]
    return None, None


def _resolve_article(conn, article_id: str | None, code: str | None, title: str | None):
    if article_id:
        row = conn.execute("SELECT * FROM cost_articles WHERE id = %s", (article_id,)).fetchone()
        if row:
            return str(row["id"]), row["code"], row["title"]
    if code:
        row = conn.execute("SELECT * FROM cost_articles WHERE code = %s", (code,)).fetchone()
        if row:
            return str(row["id"]), row["code"], row["title"]
    return article_id, code, title


def _resolve_account(conn, account_id: str | None, label: str | None, org_id: str | None):
    if account_id:
        row = conn.execute("SELECT * FROM org_bank_accounts WHERE id = %s", (account_id,)).fetchone()
        if row:
            lbl = row.get("bank_name") or row["label"]
            return str(row["id"]), f"{lbl} {row['account_number']}"
    if label and org_id:
        row = conn.execute(
            """
            SELECT * FROM org_bank_accounts
            WHERE organization_id = %s AND (label ILIKE %s OR account_number = %s)
            LIMIT 1
            """,
            (org_id, label, label),
        ).fetchone()
        if row:
            lbl = row.get("bank_name") or row["label"]
            return str(row["id"]), f"{lbl} {row['account_number']}"
    return account_id, label


def _insert_request(conn, data: dict, ocr_json: dict | None = None) -> dict:
    org_id, org_name = _resolve_org(
        conn, data.get("organization_id"), data.get("organization_name")
    )
    art_id, art_code, art_title = _resolve_article(
        conn,
        data.get("cost_article_id"),
        data.get("cost_article_code"),
        data.get("cost_article_title"),
    )
    acc_id, acc_label = _resolve_account(
        conn, data.get("pay_from_account_id"), data.get("pay_from_label"), org_id
    )
    cp_id = data.get("counterparty_id")
    cp_name = data.get("counterparty_name") or data.get("payee_name")
    if cp_name and not cp_id:
        existing = conn.execute(
            "SELECT id FROM counterparties WHERE lower(name) = lower(%s) LIMIT 1",
            (cp_name,),
        ).fetchone()
        if existing:
            cp_id = str(existing["id"])

    status = data.get("status") or "draft"
    if status not in STATUSES:
        status = "draft"
    paid = bool(data.get("paid", False))
    if paid:
        status = "paid"

    invoice_date = _parse_date(data.get("invoice_date")) or date.today()
    invoice_number = data.get("invoice_number") or "-"

    row = conn.execute(
        """
        INSERT INTO payment_requests (
          organization_id, organization_name, applicant, subject,
          cost_article_id, cost_article_code, cost_article_title,
          counterparty_id, counterparty_name, invoice_number, invoice_date,
          pay_by, amount, pay_from_account_id, pay_from_label,
          paid, paid_at, approved, is_template, send_to_payment,
          source_file, attachment_path, ocr_json, status
        ) VALUES (
          %s,%s,%s,%s,
          %s,%s,%s,
          %s,%s,%s,%s,
          %s,%s,%s,%s,
          %s,%s,%s,%s,%s,
          %s,%s,%s::jsonb,%s
        )
        RETURNING *
        """,
        (
            org_id,
            org_name,
            data.get("applicant"),
            data.get("subject"),
            art_id,
            art_code,
            art_title,
            cp_id,
            cp_name,
            invoice_number,
            invoice_date,
            _parse_date(data.get("pay_by")),
            normalize_amount(data.get("amount")),
            acc_id,
            acc_label,
            paid,
            _parse_date(data.get("paid_at")),
            bool(data.get("approved", False)),
            bool(data.get("is_template", False)),
            bool(data.get("send_to_payment", False)),
            data.get("source_file"),
            data.get("attachment_path"),
            json.dumps(ocr_json or data.get("ocr_json") or {}, ensure_ascii=False),
            status,
        ),
    ).fetchone()
    return row


@app.get("/api/v1/requests")
async def list_requests(
    limit: int = 200,
    status: str | None = None,
    organization_id: str | None = None,
    q: str | None = None,
    pay_by_from: str | None = None,
    pay_by_to: str | None = None,
    paid: bool | None = None,
    send_to_payment: bool | None = None,
    applicant: str | None = None,
    counterparty: str | None = None,
    x_access_token: str | None = Header(default=None),
) -> dict:
    _check_token(x_access_token)
    sql = _request_select() + " WHERE COALESCE(pr.is_template, false) = false"
    params: list[Any] = []
    if status:
        sql += " AND pr.status = %s"
        params.append(status)
    if organization_id and organization_id != "all":
        sql += " AND pr.organization_id = %s"
        params.append(organization_id)
    if paid is not None:
        sql += " AND pr.paid = %s"
        params.append(paid)
    if send_to_payment is not None:
        sql += " AND pr.send_to_payment = %s"
        params.append(send_to_payment)
    if applicant:
        sql += " AND pr.applicant ILIKE %s"
        params.append(f"%{applicant}%")
    if counterparty:
        sql += " AND pr.counterparty_name ILIKE %s"
        params.append(f"%{counterparty}%")
    if pay_by_from:
        sql += " AND pr.pay_by >= %s"
        params.append(_parse_date(pay_by_from))
    if pay_by_to:
        sql += " AND pr.pay_by <= %s"
        params.append(_parse_date(pay_by_to))
    if q:
        sql += """
          AND (
            pr.subject ILIKE %s OR pr.counterparty_name ILIKE %s
            OR pr.invoice_number ILIKE %s OR pr.applicant ILIKE %s
            OR CAST(pr.number AS TEXT) ILIKE %s
          )
        """
        like = f"%{q}%"
        params.extend([like, like, like, like, like])
    sql += " ORDER BY pr.created_at DESC LIMIT %s"
    params.append(min(limit, 500))
    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    return {"items": [_row_request(r) for r in rows]}


@app.get("/api/v1/requests/{request_id}")
async def get_request(
    request_id: str, x_access_token: str | None = Header(default=None)
) -> dict:
    _check_token(x_access_token)
    with get_conn() as conn:
        row = conn.execute(
            _request_select() + " WHERE pr.id = %s", (request_id,)
        ).fetchone()
    if not row:
        raise HTTPException(404, "request not found")
    return _row_request(row)


@app.post("/api/v1/requests")
async def create_request(
    body: RequestCreate, x_access_token: str | None = Header(default=None)
) -> dict:
    _check_token(x_access_token)
    payload = body.model_dump()
    extra = {
        k: payload.pop(k, None)
        for k in ("inn", "kpp", "bic", "account", "vat", "payer_name", "payee_name", "job_id")
    }
    ocr_json = payload.get("ocr_json") or {}
    ocr_json.update({k: v for k, v in extra.items() if v is not None and k != "job_id"})
    payload["ocr_json"] = ocr_json

    with get_conn() as conn:
        row = _insert_request(conn, payload, ocr_json)
        if body.job_id:
            conn.execute(
                """
                UPDATE recognition_jobs
                SET payment_request_id = %s, status = 'confirmed'
                WHERE id = %s
                """,
                (str(row["id"]), body.job_id),
            )
        full = conn.execute(
            _request_select() + " WHERE pr.id = %s", (str(row["id"]),)
        ).fetchone()
    return _row_request(full)


@app.patch("/api/v1/requests/{request_id}")
async def update_request(
    request_id: str,
    body: RequestUpdate,
    x_access_token: str | None = Header(default=None),
) -> dict:
    _check_token(x_access_token)
    data = {k: v for k, v in body.model_dump().items() if v is not None}
    if not data:
        raise HTTPException(400, "no fields to update")

    with get_conn() as conn:
        if "organization_id" in data or "organization_name" in data:
            oid, oname = _resolve_org(
                conn, data.get("organization_id"), data.get("organization_name")
            )
            data["organization_id"] = oid
            data["organization_name"] = oname
        if any(k in data for k in ("cost_article_id", "cost_article_code", "cost_article_title")):
            aid, acode, atitle = _resolve_article(
                conn,
                data.get("cost_article_id"),
                data.get("cost_article_code"),
                data.get("cost_article_title"),
            )
            data["cost_article_id"] = aid
            data["cost_article_code"] = acode
            data["cost_article_title"] = atitle
        if "pay_from_account_id" in data or "pay_from_label" in data:
            acc_id, acc_label = _resolve_account(
                conn,
                data.get("pay_from_account_id"),
                data.get("pay_from_label"),
                data.get("organization_id"),
            )
            data["pay_from_account_id"] = acc_id
            data["pay_from_label"] = acc_label

        if data.get("paid") is True:
            data["status"] = "paid"
            if not data.get("paid_at"):
                data["paid_at"] = date.today()
        if data.get("approved") is True and data.get("status") in (None, "draft", "needs_review"):
            data["status"] = "approved"
        if data.get("send_to_payment") is True and data.get("status") in (
            None,
            "draft",
            "needs_review",
            "approved",
        ):
            data.setdefault("status", "to_pay")
            if data.get("status") == "approved":
                data["status"] = "to_pay"

        sets: list[str] = []
        params: list[Any] = []
        mapping = {
            "applicant": "applicant",
            "subject": "subject",
            "organization_id": "organization_id",
            "organization_name": "organization_name",
            "counterparty_id": "counterparty_id",
            "counterparty_name": "counterparty_name",
            "cost_article_id": "cost_article_id",
            "cost_article_code": "cost_article_code",
            "cost_article_title": "cost_article_title",
            "invoice_number": "invoice_number",
            "invoice_date": "invoice_date",
            "pay_by": "pay_by",
            "amount": "amount",
            "pay_from_account_id": "pay_from_account_id",
            "pay_from_label": "pay_from_label",
            "status": "status",
            "paid": "paid",
            "paid_at": "paid_at",
            "approved": "approved",
            "is_template": "is_template",
            "send_to_payment": "send_to_payment",
        }
        for key, col in mapping.items():
            if key in data:
                val = data[key]
                if key in ("invoice_date", "pay_by", "paid_at"):
                    val = _parse_date(val)
                if key == "amount":
                    val = normalize_amount(val)
                sets.append(f"{col} = %s")
                params.append(val)
        if "ocr_json" in data:
            sets.append("ocr_json = %s::jsonb")
            params.append(json.dumps(data["ocr_json"], ensure_ascii=False))

        sets.append("updated_at = now()")
        params.append(request_id)
        row = conn.execute(
            f"UPDATE payment_requests SET {', '.join(sets)} WHERE id = %s RETURNING id",
            params,
        ).fetchone()
        if not row:
            raise HTTPException(404, "request not found")
        full = conn.execute(
            _request_select() + " WHERE pr.id = %s", (request_id,)
        ).fetchone()
    return _row_request(full)


@app.post("/api/v1/requests/{request_id}/status")
async def change_status(
    request_id: str,
    body: StatusChange,
    x_access_token: str | None = Header(default=None),
) -> dict:
    _check_token(x_access_token)
    if body.status not in STATUSES:
        raise HTTPException(400, f"unknown status {body.status}")
    with get_conn() as conn:
        cur = conn.execute(
            "SELECT status FROM payment_requests WHERE id = %s", (request_id,)
        ).fetchone()
        if not cur:
            raise HTTPException(404, "request not found")
        allowed = TRANSITIONS.get(cur["status"], set())
        if body.status != cur["status"] and body.status not in allowed:
            raise HTTPException(
                400,
                f"переход {cur['status']} → {body.status} недоступен",
            )
        extras = ""
        params: list[Any] = [body.status]
        if body.status == "paid":
            extras = ", paid = true, paid_at = COALESCE(paid_at, CURRENT_DATE), approved = true"
        elif body.status == "approved":
            extras = ", approved = true"
        elif body.status == "to_pay":
            extras = ", approved = true, send_to_payment = true"
        elif body.status == "rejected":
            extras = ", send_to_payment = false"
        params.append(request_id)
        conn.execute(
            f"UPDATE payment_requests SET status = %s{extras}, updated_at = now() WHERE id = %s",
            params,
        )
        full = conn.execute(
            _request_select() + " WHERE pr.id = %s", (request_id,)
        ).fetchone()
    return _row_request(full)


@app.delete("/api/v1/requests/{request_id}")
async def delete_request(
    request_id: str, x_access_token: str | None = Header(default=None)
) -> dict:
    _check_token(x_access_token)
    with get_conn() as conn:
        row = conn.execute(
            "DELETE FROM payment_requests WHERE id = %s RETURNING id", (request_id,)
        ).fetchone()
    if not row:
        raise HTTPException(404, "request not found")
    return {"ok": True, "id": request_id}


def _apply_hitl_confirm(
    conn,
    job: dict,
    *,
    fields_override: dict | None,
    applicant: str | None,
    organization_id: str | None,
    create_or_update_request: bool = True,
) -> dict:
    job_id = str(job["id"])
    base_fields = {}
    if job.get("result_json") and isinstance(job["result_json"], dict):
        base_fields = dict(job["result_json"].get("fields") or {})
    base_fields.update(fields_override or {})

    conf = field_confidence(base_fields)
    result = dict(job["result_json"] or {}) if isinstance(job.get("result_json"), dict) else {}
    result["fields"] = base_fields
    result["confidence"] = conf
    result["hitl_required"] = False
    result["hitl"] = {"action": "confirm", "at": datetime.utcnow().isoformat() + "Z"}

    conn.execute(
        """
        UPDATE recognition_jobs
        SET status = 'confirmed', result_json = %s::jsonb,
            finished_at = coalesce(finished_at, now()), error = NULL
        WHERE id = %s
        """,
        (json.dumps(result, ensure_ascii=False), job_id),
    )

    request_row = None
    if not create_or_update_request:
        return {
            "job_id": job_id,
            "status": "confirmed",
            "fields": base_fields,
            "confidence": conf,
            "request": None,
        }

    ocr_json = {
        "fields": base_fields,
        "confidence": conf,
        "job_id": job_id,
        "mode": result.get("mode"),
        "hitl_required": False,
        "processing_status": "confirmed",
    }
    linked_id = str(job["payment_request_id"]) if job.get("payment_request_id") else None
    if linked_id:
        org_id, org_name = _resolve_org(conn, organization_id, None)
        conn.execute(
            """
            UPDATE payment_requests SET
              applicant = COALESCE(NULLIF(%s, ''), applicant),
              subject = COALESCE(NULLIF(%s, ''), subject),
              organization_id = COALESCE(%s, organization_id),
              organization_name = COALESCE(%s, organization_name),
              counterparty_name = COALESCE(%s, counterparty_name),
              invoice_number = COALESCE(NULLIF(%s, ''), invoice_number),
              invoice_date = COALESCE(%s::date, invoice_date),
              pay_by = COALESCE(%s::date, pay_by),
              amount = COALESCE(%s, amount),
              status = 'approved',
              approved = true,
              ocr_json = %s::jsonb,
              updated_at = now()
            WHERE id = %s
            """,
            (
                applicant or "HITL",
                base_fields.get("subject"),
                org_id,
                org_name,
                base_fields.get("counterparty_name") or base_fields.get("payee_name"),
                base_fields.get("invoice_number"),
                _parse_date(base_fields.get("invoice_date")),
                _parse_date(base_fields.get("pay_by")),
                normalize_amount(base_fields.get("amount")),
                json.dumps(ocr_json, ensure_ascii=False),
                linked_id,
            ),
        )
        request_row = conn.execute(
            _request_select() + " WHERE pr.id = %s", (linked_id,)
        ).fetchone()
    else:
        payload = {
            "applicant": applicant or "HITL",
            "subject": base_fields.get("subject"),
            "organization_id": organization_id,
            "counterparty_name": base_fields.get("counterparty_name")
            or base_fields.get("payee_name"),
            "invoice_number": base_fields.get("invoice_number"),
            "invoice_date": base_fields.get("invoice_date"),
            "pay_by": base_fields.get("pay_by"),
            "amount": base_fields.get("amount"),
            "source_file": job["filename"],
            "attachment_path": job.get("stored_path"),
            "status": "approved",
            "approved": True,
        }
        request_row = _insert_request(conn, payload, ocr_json)
        conn.execute(
            "UPDATE recognition_jobs SET payment_request_id = %s WHERE id = %s",
            (str(request_row["id"]), job_id),
        )
        request_row = conn.execute(
            _request_select() + " WHERE pr.id = %s", (str(request_row["id"]),)
        ).fetchone()

    return {
        "job_id": job_id,
        "status": "confirmed",
        "fields": base_fields,
        "confidence": conf,
        "request": _row_request(request_row) if request_row else None,
    }


@app.post("/api/v1/jobs/{job_id}/confirm")
async def hitl_confirm(
    job_id: str,
    body: HitlConfirm,
    x_access_token: str | None = Header(default=None),
) -> dict:
    _check_token(x_access_token)
    with get_conn() as conn:
        job = conn.execute(
            "SELECT * FROM recognition_jobs WHERE id = %s", (job_id,)
        ).fetchone()
        if not job:
            raise HTTPException(404, "job not found")
        return _apply_hitl_confirm(
            conn,
            dict(job),
            fields_override=body.fields or {},
            applicant=body.applicant,
            organization_id=body.organization_id,
            create_or_update_request=body.create_request,
        )


@app.post("/api/v1/jobs/{job_id}/reject")
async def hitl_reject(
    job_id: str,
    body: HitlReject,
    x_access_token: str | None = Header(default=None),
) -> dict:
    _check_token(x_access_token)
    with get_conn() as conn:
        job = conn.execute(
            "SELECT id, result_json, payment_request_id FROM recognition_jobs WHERE id = %s",
            (job_id,),
        ).fetchone()
        if not job:
            raise HTTPException(404, "job not found")
        result = dict(job["result_json"] or {}) if isinstance(job["result_json"], dict) else {}
        result["hitl"] = {
            "action": "reject",
            "reason": body.reason,
            "at": datetime.utcnow().isoformat() + "Z",
        }
        result["hitl_required"] = False
        conn.execute(
            """
            UPDATE recognition_jobs
            SET status = 'rejected', result_json = %s::jsonb, error = %s, finished_at = now()
            WHERE id = %s
            """,
            (json.dumps(result, ensure_ascii=False), body.reason, job_id),
        )
        if job.get("payment_request_id"):
            conn.execute(
                """
                UPDATE payment_requests
                SET status = 'rejected', send_to_payment = false,
                    ocr_json = COALESCE(ocr_json, '{}'::jsonb) || %s::jsonb,
                    updated_at = now()
                WHERE id = %s
                """,
                (
                    json.dumps(
                        {"hitl_required": False, "processing_status": "rejected"},
                        ensure_ascii=False,
                    ),
                    str(job["payment_request_id"]),
                ),
            )
    return {"job_id": job_id, "status": "rejected", "reason": body.reason}


@app.post("/api/v1/jobs/bulk-confirm")
async def hitl_bulk_confirm(
    body: HitlBulkConfirm, x_access_token: str | None = Header(default=None)
) -> dict:
    """Пакетное подтверждение. По умолчанию только high-confidence (safe)."""
    _check_token(x_access_token)
    if not body.job_ids:
        raise HTTPException(400, "job_ids required")
    confirmed = []
    skipped = []
    with get_conn() as conn:
        for jid in body.job_ids:
            job = conn.execute(
                "SELECT * FROM recognition_jobs WHERE id = %s", (jid,)
            ).fetchone()
            if not job:
                skipped.append({"job_id": jid, "reason": "not_found"})
                continue
            if job["status"] in ("confirmed", "rejected"):
                skipped.append({"job_id": jid, "reason": f"already_{job['status']}"})
                continue
            if job["status"] in ("uploaded", "processing", "queued"):
                skipped.append({"job_id": jid, "reason": "still_processing"})
                continue
            result = job["result_json"] if isinstance(job["result_json"], dict) else {}
            conf = (result or {}).get("confidence") or {}
            if body.only_high_confidence and conf.get("needs_hitl", True):
                skipped.append({"job_id": jid, "reason": "needs_hitl"})
                continue
            out = _apply_hitl_confirm(
                conn,
                dict(job),
                fields_override={},
                applicant=body.applicant,
                organization_id=body.organization_id,
                create_or_update_request=True,
            )
            confirmed.append(out["job_id"])
    return {
        "confirmed": confirmed,
        "skipped": skipped,
        "count": len(confirmed),
    }


@app.post("/api/v1/jobs/bulk-reject")
async def hitl_bulk_reject(
    body: HitlBulkReject, x_access_token: str | None = Header(default=None)
) -> dict:
    _check_token(x_access_token)
    if not body.job_ids:
        raise HTTPException(400, "job_ids required")
    rejected = []
    for jid in body.job_ids:
        try:
            await hitl_reject(jid, HitlReject(reason=body.reason), x_access_token)
            rejected.append(jid)
        except HTTPException:
            continue
    return {"rejected": rejected, "count": len(rejected)}


# ── Payment sheets ──────────────────────────────────────────────────────────


@app.get("/api/v1/sheets")
async def list_sheets(
    limit: int = 50, x_access_token: str | None = Header(default=None)
) -> dict:
    _check_token(x_access_token)
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT * FROM payment_sheets
            ORDER BY created_at DESC
            LIMIT %s
            """,
            (min(limit, 200),),
        ).fetchall()
    return {
        "items": [
            {
                "id": str(r["id"]),
                "number": r["number"],
                "title": r["title"],
                "organization_id": str(r["organization_id"]) if r.get("organization_id") else None,
                "organization_name": r.get("organization_name"),
                "sheet_date": _iso(r.get("sheet_date")),
                "status": r["status"],
                "pdf_path": r.get("pdf_path"),
                "total_amount": float(r["total_amount"] or 0),
                "created_by": r.get("created_by"),
                "created_at": _iso(r.get("created_at")),
                "pdf_url": f"/api/v1/sheets/{r['id']}/pdf" if r.get("pdf_path") else None,
            }
            for r in rows
        ]
    }


@app.get("/api/v1/sheets/{sheet_id}")
async def get_sheet(
    sheet_id: str, x_access_token: str | None = Header(default=None)
) -> dict:
    _check_token(x_access_token)
    with get_conn() as conn:
        sheet = conn.execute(
            "SELECT * FROM payment_sheets WHERE id = %s", (sheet_id,)
        ).fetchone()
        if not sheet:
            raise HTTPException(404, "sheet not found")
        items = conn.execute(
            """
            SELECT * FROM payment_sheet_items
            WHERE sheet_id = %s ORDER BY seq
            """,
            (sheet_id,),
        ).fetchall()
    return {
        "id": str(sheet["id"]),
        "number": sheet["number"],
        "title": sheet["title"],
        "organization_id": str(sheet["organization_id"]) if sheet.get("organization_id") else None,
        "organization_name": sheet.get("organization_name"),
        "sheet_date": _iso(sheet.get("sheet_date")),
        "status": sheet["status"],
        "pdf_path": sheet.get("pdf_path"),
        "pdf_url": f"/api/v1/sheets/{sheet_id}/pdf" if sheet.get("pdf_path") else None,
        "total_amount": float(sheet["total_amount"] or 0),
        "created_by": sheet.get("created_by"),
        "created_at": _iso(sheet.get("created_at")),
        "items": [
            {
                "id": str(i["id"]),
                "seq": i["seq"],
                "payment_request_id": str(i["payment_request_id"]) if i.get("payment_request_id") else None,
                "request_number": i.get("request_number"),
                "invoice_number": i.get("invoice_number"),
                "invoice_date": _iso(i.get("invoice_date")),
                "counterparty_name": i.get("counterparty_name"),
                "amount": float(i["amount"]) if i.get("amount") is not None else None,
                "subject": i.get("subject"),
                "pay_by": _iso(i.get("pay_by")),
                "pay_from_label": i.get("pay_from_label"),
                "source_file": i.get("source_file"),
            }
            for i in items
        ],
    }


@app.post("/api/v1/sheets")
async def create_sheet(
    body: SheetCreate, x_access_token: str | None = Header(default=None)
) -> dict:
    _check_token(x_access_token)
    sheet_date = body.sheet_date or date.today()
    with get_conn() as conn:
        if body.request_ids:
            placeholders = ",".join(["%s"] * len(body.request_ids))
            reqs = conn.execute(
                f"""
                SELECT * FROM payment_requests
                WHERE id IN ({placeholders})
                  AND COALESCE(is_template, false) = false
                ORDER BY number
                """,
                body.request_ids,
            ).fetchall()
        else:
            q = """
                SELECT * FROM payment_requests
                WHERE send_to_payment = true
                  AND paid = false
                  AND COALESCE(is_template, false) = false
                  AND status NOT IN ('rejected', 'paid')
            """
            params: list[Any] = []
            if body.organization_id:
                q += " AND organization_id = %s"
                params.append(body.organization_id)
            q += " ORDER BY number"
            reqs = conn.execute(q, params).fetchall()

        if not reqs:
            raise HTTPException(400, "нет заявок с галочкой «передать на оплату»")

        org_id = body.organization_id or (
            str(reqs[0]["organization_id"]) if reqs[0].get("organization_id") else None
        )
        org_name = None
        director = None
        fin_dir = None
        if org_id:
            org = conn.execute(
                "SELECT * FROM organizations WHERE id = %s", (org_id,)
            ).fetchone()
            if org:
                org_name = org["name"]
                director = org.get("director_name")
                fin_dir = org.get("finance_director_name")

        total = sum(float(r["amount"] or 0) for r in reqs)
        title = body.title or f"Платежная ведомость на {sheet_date.strftime('%d.%m.%Y')}"

        sheet = conn.execute(
            """
            INSERT INTO payment_sheets
              (title, organization_id, organization_name, sheet_date, status, total_amount, created_by)
            VALUES (%s,%s,%s,%s,'ready',%s,%s)
            RETURNING *
            """,
            (title, org_id, org_name, sheet_date, total, body.created_by),
        ).fetchone()
        sheet_id = str(sheet["id"])

        items_data = []
        for seq, r in enumerate(reqs, 1):
            item = conn.execute(
                """
                INSERT INTO payment_sheet_items (
                  sheet_id, payment_request_id, seq, request_number,
                  invoice_number, invoice_date, counterparty_name, amount,
                  subject, pay_by, pay_from_account_id, pay_from_label,
                  source_file, attachment_path
                ) VALUES (
                  %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s
                ) RETURNING *
                """,
                (
                    sheet_id,
                    str(r["id"]),
                    seq,
                    r["number"],
                    r.get("invoice_number"),
                    r.get("invoice_date"),
                    r.get("counterparty_name"),
                    r.get("amount"),
                    r.get("subject"),
                    r.get("pay_by"),
                    r.get("pay_from_account_id"),
                    r.get("pay_from_label"),
                    r.get("source_file"),
                    r.get("attachment_path"),
                ),
            ).fetchone()
            items_data.append(dict(item))
            conn.execute(
                """
                UPDATE payment_requests
                SET status = 'to_pay', send_to_payment = true, approved = true, updated_at = now()
                WHERE id = %s AND status NOT IN ('paid', 'rejected')
                """,
                (str(r["id"]),),
            )

        accounts = []
        if org_id:
            accounts = [
                dict(a)
                for a in conn.execute(
                    "SELECT * FROM org_bank_accounts WHERE organization_id = %s",
                    (org_id,),
                ).fetchall()
            ]
        else:
            accounts = [
                dict(a) for a in conn.execute("SELECT * FROM org_bank_accounts").fetchall()
            ]

        pdf_name = f"sheet_{sheet['number']}_{sheet_id[:8]}.pdf"
        pdf_path = Path(settings.sheets_dir) / pdf_name
        sheet_dict = dict(sheet)
        sheet_dict["director_name"] = director
        sheet_dict["finance_director_name"] = fin_dir
        build_payment_sheet_pdf(sheet_dict, items_data, accounts, pdf_path)

        final_path = pdf_path
        if body.include_attachments:
            atts = []
            for it in items_data:
                p = it.get("attachment_path")
                if p and Path(p).exists() and Path(p).suffix.lower() == ".pdf":
                    atts.append(Path(p))
            if atts:
                merged = Path(settings.sheets_dir) / f"sheet_{sheet['number']}_{sheet_id[:8]}_full.pdf"
                final_path = merge_pdfs(pdf_path, atts, merged)

        conn.execute(
            "UPDATE payment_sheets SET pdf_path = %s, updated_at = now() WHERE id = %s",
            (str(final_path), sheet_id),
        )

    return await get_sheet(sheet_id, x_access_token)


@app.get("/api/v1/sheets/{sheet_id}/pdf")
async def download_sheet_pdf(
    sheet_id: str, x_access_token: str | None = Header(default=None)
):
    _check_token(x_access_token)
    with get_conn() as conn:
        sheet = conn.execute(
            "SELECT pdf_path, number FROM payment_sheets WHERE id = %s", (sheet_id,)
        ).fetchone()
    if not sheet or not sheet.get("pdf_path"):
        raise HTTPException(404, "pdf not found")
    path = Path(sheet["pdf_path"])
    if not path.exists():
        raise HTTPException(404, "pdf file missing on disk")
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=f"platezhnaya_vedomost_{sheet['number']}.pdf",
    )


@app.get("/api/v1/files/{job_id}")
async def get_upload_file(
    job_id: str, x_access_token: str | None = Header(default=None)
):
    _check_token(x_access_token)
    with get_conn() as conn:
        job = conn.execute(
            "SELECT filename, stored_path FROM recognition_jobs WHERE id = %s",
            (job_id,),
        ).fetchone()
    if not job:
        # try as request attachment by request id
        with get_conn() as conn:
            req = conn.execute(
                "SELECT source_file, attachment_path FROM payment_requests WHERE id = %s",
                (job_id,),
            ).fetchone()
        if not req or not req.get("attachment_path"):
            raise HTTPException(404, "file not found")
        path = Path(req["attachment_path"])
        if not path.exists():
            raise HTTPException(404, "file missing")
        return FileResponse(path, filename=req.get("source_file") or path.name)
    path = Path(job["stored_path"])
    if not path.exists():
        raise HTTPException(404, "file missing")
    return FileResponse(path, filename=job["filename"])


@app.get("/api/v1/meta/statuses")
async def meta_statuses() -> dict:
    return {
        "statuses": list(STATUSES),
        "transitions": {k: sorted(v) for k, v in TRANSITIONS.items()},
        "labels": {
            "draft": "Черновик",
            "needs_review": "На проверке",
            "approved": "Утверждена",
            "to_pay": "К оплате",
            "paid": "Оплачено",
            "rejected": "Отклонена",
        },
    }
