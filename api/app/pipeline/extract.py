"""Распознавание: stub → позже OpenCV + Docling/PaddleOCR + Ollama.

На CPU без GPU: OCR-текст → маленькая LLM (qwen2.5:3b). Vision-модели не тянем.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import httpx

from app.config import settings
from app.pipeline.validators import field_confidence

log = logging.getLogger("kazna.pipeline")

EXTRACT_PROMPT = """Извлеки реквизиты счёта/платёжки из текста. Ответь ТОЛЬКО JSON:
{
  "invoice_number": "",
  "invoice_date": "",
  "counterparty_name": "",
  "inn": "",
  "bic": "",
  "account": "",
  "amount": "",
  "subject": "",
  "pay_by": ""
}
Текст:
"""


async def _ollama_available() -> bool:
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            r = await client.get(f"{settings.ollama_base_url}/api/tags")
            return r.status_code == 200
    except Exception:
        return False


async def _ollama_extract(text: str) -> dict | None:
    payload = {
        "model": settings.ollama_model,
        "prompt": EXTRACT_PROMPT + text[:6000],
        "stream": False,
        "format": "json",
    }
    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            r = await client.post(f"{settings.ollama_base_url}/api/generate", json=payload)
            r.raise_for_status()
            raw = r.json().get("response", "{}")
            return json.loads(raw)
    except Exception as exc:
        log.warning("ollama extract failed: %s", exc)
        return None


def _stub_ocr_text(path: Path) -> str:
    """Заглушка OCR: имя файла + пометка. Реальный PaddleOCR — следующий шаг."""
    return (
        f"[OCR stub] файл: {path.name}\n"
        "Контрагент: (не распознано)\n"
        "ИНН: \n"
        "Сумма: \n"
        "Номер счёта: \n"
    )


async def extract_fields(file_path: str) -> dict:
    path = Path(file_path)
    ocr_text = _stub_ocr_text(path)
    mode = "stub"

    fields: dict = {
        "invoice_number": None,
        "invoice_date": None,
        "counterparty_name": None,
        "inn": None,
        "bic": None,
        "account": None,
        "amount": None,
        "subject": path.stem[:120],
        "pay_by": None,
        "source_filename": path.name,
    }

    if await _ollama_available():
        llm = await _ollama_extract(ocr_text)
        if llm:
            mode = "stub_ocr+ollama"
            for key in (
                "invoice_number",
                "invoice_date",
                "counterparty_name",
                "inn",
                "bic",
                "account",
                "amount",
                "subject",
                "pay_by",
            ):
                if llm.get(key):
                    fields[key] = llm[key]
    else:
        mode = "stub_ocr_only"

    confidence = field_confidence(fields)
    return {
        "mode": mode,
        "ollama_model": settings.ollama_model,
        "ocr_text_preview": ocr_text[:500],
        "fields": fields,
        "confidence": confidence,
    }
