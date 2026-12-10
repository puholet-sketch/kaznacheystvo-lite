from __future__ import annotations

import json
import logging
import uuid
from pathlib import Path

import httpx
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.db import get_conn, ping_db
from app.pipeline.extract import extract_fields

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("kazna.api")

app = FastAPI(title="Казначейство Лайт", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _ensure_upload_dir() -> None:
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)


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
                    settings.ollama_model in (m or "") or (m or "").startswith(settings.ollama_model.split(":")[0])
                    for m in models
                ),
            }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


@app.get("/health")
async def health() -> dict:
    db_ok = ping_db()
    ollama = await _ollama_status()
    return {
        "ok": db_ok,
        "service": settings.app_name,
        "build": settings.build_stamp,
        "store": "postgres" if db_ok else "down",
        "ollama": ollama,
    }


@app.get("/")
async def root() -> dict:
    return {"service": settings.app_name, "health": "/health", "docs": "/docs"}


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
            VALUES (%s, %s, %s, 'queued')
            """,
            (str(job_id), file.filename, str(dest)),
        )

    # Синхронный stub-pipeline (async OCR worker — позже)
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
            "SELECT id, filename, status, result_json, error, created_at, finished_at FROM recognition_jobs WHERE id = %s",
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
        "created_at": row["created_at"].isoformat() if row["created_at"] else None,
        "finished_at": row["finished_at"].isoformat() if row["finished_at"] else None,
    }


@app.get("/api/v1/requests")
async def list_requests(limit: int = 50) -> dict:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, number, applicant, subject, amount, pay_by, paid, status, created_at
            FROM payment_requests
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
                "applicant": r["applicant"],
                "subject": r["subject"],
                "amount": float(r["amount"]) if r["amount"] is not None else None,
                "pay_by": r["pay_by"].isoformat() if r["pay_by"] else None,
                "paid": r["paid"],
                "status": r["status"],
                "created_at": r["created_at"].isoformat() if r["created_at"] else None,
            }
            for r in rows
        ]
    }
