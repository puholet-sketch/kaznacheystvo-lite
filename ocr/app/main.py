from __future__ import annotations

import logging
import uuid
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from app.engine import engine_ready, extract_text

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("kazna.ocr.api")

app = FastAPI(title="Казначейство Лайт OCR", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_TMP = Path("/tmp/kazna-ocr")
UPLOAD_TMP.mkdir(parents=True, exist_ok=True)


@app.get("/health")
def health() -> dict:
    info = engine_ready()
    return {
        "ok": bool(info.get("tesseract")),
        "service": "kazna-ocr",
        "engine": "tesseract-rus+eng",
        **info,
    }


@app.post("/ocr")
async def ocr_upload(file: UploadFile = File(...)) -> dict:
    if not file.filename:
        raise HTTPException(400, "filename required")
    suffix = Path(file.filename).suffix.lower() or ".bin"
    dest = UPLOAD_TMP / f"{uuid.uuid4()}{suffix}"
    try:
        dest.write_bytes(await file.read())
        result = extract_text(str(dest))
        return {"ok": True, "filename": file.filename, **result}
    except Exception as exc:
        log.exception("ocr failed")
        raise HTTPException(500, f"ocr error: {exc}") from exc
    finally:
        dest.unlink(missing_ok=True)


@app.post("/ocr/path")
async def ocr_path(payload: dict) -> dict:
    path = payload.get("path")
    if not path:
        raise HTTPException(400, "path required")
    p = Path(path)
    if not p.is_file():
        raise HTTPException(404, f"file not found: {path}")
    try:
        result = extract_text(str(p))
        return {"ok": True, "filename": p.name, **result}
    except Exception as exc:
        log.exception("ocr path failed")
        raise HTTPException(500, f"ocr error: {exc}") from exc
