from __future__ import annotations

import json
import logging
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.db import get_conn, ping_db
from app.pipeline.extract import extract_fields
from app.pipeline.validators import field_confidence, normalize_amount
from app.schemas import HitlConfirm, HitlReject, RequestCreate, RequestUpdate

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("kazna.api")

app = FastAPI(title="Казначейство Лайт", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _ensure_upload_dir() -> None:
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)


def _iso(v: Any) -> Any:
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return v


def _row_request(r: dict) -> dict:
    return {
        "id": str(r["id"]),
        "number": r["number"],
        "applicant": r["applicant"],
        "subject": r["subject"],
        "counterparty_name": r.get("counterparty_name"),
        "invoice_number": r.get("invoice_number"),
        "invoice_date": _iso(r.get("invoice_date")),
        "pay_by": _iso(r.get("pay_by")),
        "amount": float(r["amount"]) if r.get("amount") is not None else None,
        "paid": r.get("paid"),
        "approved": r.get("approved"),
        "send_to_payment": r.get("send_to_payment"),
        "status": r["status"],
        "source_file": r.get("source_file"),
        "ocr_json": r.get("ocr_json"),
        "created_at": _iso(r.get("created_at")),
        "updated_at": _iso(r.get("updated_at")),
    }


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


@app.post("/api/v1/documents/upload")
async def upload_document(file: UploadFile = File(...)) -> dict:
    if not file.filename:
        raise HTTPException(400, "filename required")

    suffix = Path(file.filename).suffix.lower() or ".bin"
    job_id = uuid.uuid4()
    dest = Path(settings.upload_dir) / f"{job_id}{suffix}"
    content = await file.read()
    dest.write_bytes(content)

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO recognition_jobs (id, filename, stored_path, status)
            VALUES (%s, %s, %s, 'processing')
            """,
            (str(job_id), file.filename, str(dest)),
        )

    try:
        result = await extract_fields(str(dest))
        status = "needs_hitl" if result["confidence"]["needs_hitl"] else "done"
        with get_conn() as conn:
            conn.execute(
                """
                UPDATE recognition_jobs
                SET status = %s, result_json = %s::jsonb, finished_at = now()
                WHERE id = %s
                """,
                (status, json.dumps(result, ensure_ascii=False), str(job_id)),
            )
        return {"job_id": str(job_id), "status": status, "result": result}
    except Exception as exc:
        log.exception("pipeline failed")
        with get_conn() as conn:
            conn.execute(
                """
                UPDATE recognition_jobs
                SET status = 'error', error = %s, finished_at = now()
                WHERE id = %s
                """,
                (str(exc), str(job_id)),
            )
        raise HTTPException(500, f"pipeline error: {exc}") from exc


@app.get("/api/v1/jobs/{job_id}")
async def get_job(job_id: str) -> dict:
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT id, filename, status, result_json, error, payment_request_id,
                   created_at, finished_at
            FROM recognition_jobs WHERE id = %s
            """,
            (job_id,),
        ).fetchone()
    if not row:
        raise HTTPException(404, "job not found")
    return {
        "id": str(row["id"]),
        "filename": row["filename"],
        "status": row["status"],
        "result": row["result_json"],
        "error": row["error"],
        "payment_request_id": str(row["payment_request_id"]) if row["payment_request_id"] else None,
        "created_at": _iso(row["created_at"]),
        "finished_at": _iso(row["finished_at"]),
    }


@app.get("/api/v1/jobs")
async def list_jobs(limit: int = 30) -> dict:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, filename, status, created_at, finished_at, payment_request_id
            FROM recognition_jobs
            ORDER BY created_at DESC
            LIMIT %s
            """,
            (min(limit, 100),),
        ).fetchall()
    return {
        "items": [
            {
                "id": str(r["id"]),
                "filename": r["filename"],
                "status": r["status"],
                "payment_request_id": str(r["payment_request_id"]) if r["payment_request_id"] else None,
                "created_at": _iso(r["created_at"]),
                "finished_at": _iso(r["finished_at"]),
            }
            for r in rows
        ]
    }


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
                return datetime.strptime(s if len(s) >= 8 else str(v), fmt).date()
            except ValueError:
                continue
    return None


def _insert_request(conn, data: dict, ocr_json: dict | None = None) -> dict:
    row = conn.execute(
        """
        INSERT INTO payment_requests (
          applicant, subject, counterparty_name, invoice_number, invoice_date,
          pay_by, amount, source_file, ocr_json, status, approved
        ) VALUES (
          %s, %s, %s, %s, %s,
          %s, %s, %s, %s::jsonb, %s, %s
        )
        RETURNING *
        """,
        (
            data.get("applicant"),
            data.get("subject"),
            data.get("counterparty_name") or data.get("payee_name"),
            data.get("invoice_number"),
            _parse_date(data.get("invoice_date")),
            _parse_date(data.get("pay_by")),
            normalize_amount(data.get("amount")),
            data.get("source_file"),
            json.dumps(ocr_json or data.get("ocr_json") or {}, ensure_ascii=False),
            data.get("status") or "draft",
            bool(data.get("approved", False)),
        ),
    ).fetchone()
    return row


@app.get("/api/v1/requests")
async def list_requests(limit: int = 50, status: str | None = None) -> dict:
    q = """
        SELECT * FROM payment_requests
    """
    params: list[Any] = []
    if status:
        q += " WHERE status = %s"
        params.append(status)
    q += " ORDER BY created_at DESC LIMIT %s"
    params.append(min(limit, 200))
    with get_conn() as conn:
        rows = conn.execute(q, params).fetchall()
    return {"items": [_row_request(r) for r in rows]}


@app.get("/api/v1/requests/{request_id}")
async def get_request(request_id: str) -> dict:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM payment_requests WHERE id = %s", (request_id,)
        ).fetchone()
    if not row:
        raise HTTPException(404, "request not found")
    return _row_request(row)


@app.post("/api/v1/requests")
async def create_request(body: RequestCreate) -> dict:
    payload = body.model_dump()
    # Складываем реквизиты в ocr_json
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
    return _row_request(row)


@app.patch("/api/v1/requests/{request_id}")
async def update_request(request_id: str, body: RequestUpdate) -> dict:
    data = {k: v for k, v in body.model_dump().items() if v is not None}
    if not data:
        raise HTTPException(400, "no fields to update")

    sets: list[str] = []
    params: list[Any] = []
    mapping = {
        "applicant": "applicant",
        "subject": "subject",
        "counterparty_name": "counterparty_name",
        "invoice_number": "invoice_number",
        "invoice_date": "invoice_date",
        "pay_by": "pay_by",
        "amount": "amount",
        "status": "status",
        "paid": "paid",
        "approved": "approved",
        "send_to_payment": "send_to_payment",
    }
    for key, col in mapping.items():
        if key in data:
            val = data[key]
            if key in ("invoice_date", "pay_by"):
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

    with get_conn() as conn:
        row = conn.execute(
            f"UPDATE payment_requests SET {', '.join(sets)} WHERE id = %s RETURNING *",
            params,
        ).fetchone()
    if not row:
        raise HTTPException(404, "request not found")
    return _row_request(row)


@app.post("/api/v1/jobs/{job_id}/confirm")
async def hitl_confirm(job_id: str, body: HitlConfirm) -> dict:
    with get_conn() as conn:
        job = conn.execute(
            "SELECT * FROM recognition_jobs WHERE id = %s", (job_id,)
        ).fetchone()
    if not job:
        raise HTTPException(404, "job not found")

    base_fields = {}
    if job["result_json"] and isinstance(job["result_json"], dict):
        base_fields = dict(job["result_json"].get("fields") or {})
    base_fields.update(body.fields or {})

    conf = field_confidence(base_fields)
    status = "confirmed" if not conf["needs_hitl"] else "needs_hitl"

    result = job["result_json"] if isinstance(job["result_json"], dict) else {}
    result = dict(result or {})
    result["fields"] = base_fields
    result["confidence"] = conf
    result["hitl"] = {"action": "confirm", "at": datetime.utcnow().isoformat() + "Z"}

    request_row = None
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE recognition_jobs
            SET status = %s, result_json = %s::jsonb, finished_at = coalesce(finished_at, now())
            WHERE id = %s
            """,
            (status if not body.create_request else "confirmed", json.dumps(result, ensure_ascii=False), job_id),
        )
        if body.create_request:
            payload = {
                "applicant": body.applicant or "HITL",
                "subject": base_fields.get("subject"),
                "counterparty_name": base_fields.get("counterparty_name")
                or base_fields.get("payee_name"),
                "invoice_number": base_fields.get("invoice_number"),
                "invoice_date": base_fields.get("invoice_date"),
                "pay_by": base_fields.get("pay_by"),
                "amount": base_fields.get("amount"),
                "source_file": job["filename"],
                "status": "approved" if not conf["needs_hitl"] else "draft",
                "approved": not conf["needs_hitl"],
            }
            ocr_json = {
                "fields": base_fields,
                "confidence": conf,
                "job_id": job_id,
                "mode": result.get("mode"),
            }
            request_row = _insert_request(conn, payload, ocr_json)
            conn.execute(
                "UPDATE recognition_jobs SET payment_request_id = %s, status = 'confirmed' WHERE id = %s",
                (str(request_row["id"]), job_id),
            )

    return {
        "job_id": job_id,
        "status": "confirmed" if body.create_request else status,
        "fields": base_fields,
        "confidence": conf,
        "request": _row_request(request_row) if request_row else None,
    }


@app.post("/api/v1/jobs/{job_id}/reject")
async def hitl_reject(job_id: str, body: HitlReject) -> dict:
    with get_conn() as conn:
        job = conn.execute(
            "SELECT id, result_json FROM recognition_jobs WHERE id = %s", (job_id,)
        ).fetchone()
        if not job:
            raise HTTPException(404, "job not found")
        result = dict(job["result_json"] or {}) if isinstance(job["result_json"], dict) else {}
        result["hitl"] = {
            "action": "reject",
            "reason": body.reason,
            "at": datetime.utcnow().isoformat() + "Z",
        }
        conn.execute(
            """
            UPDATE recognition_jobs
            SET status = 'rejected', result_json = %s::jsonb, error = %s, finished_at = now()
            WHERE id = %s
            """,
            (json.dumps(result, ensure_ascii=False), body.reason, job_id),
        )
    return {"job_id": job_id, "status": "rejected", "reason": body.reason}
