"""Распознавание: OCR worker (PaddleOCR/pdf text) → Ollama JSON → валидация."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import httpx

from app.config import settings
from app.pipeline.validators import (
    field_confidence,
    normalize_account,
    normalize_amount,
    normalize_bic,
    normalize_inn,
    normalize_kpp,
)

log = logging.getLogger("kazna.pipeline")

FIELD_KEYS = (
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
)

EXTRACT_SCHEMA = {
    "invoice_number": "номер счёта/документа",
    "invoice_date": "дата документа YYYY-MM-DD",
    "payer_name": "плательщик (наименование)",
    "payee_name": "получатель / поставщик (наименование)",
    "counterparty_name": "контрагент (обычно = получатель)",
    "inn": "ИНН получателя/контрагента (10 или 12 цифр)",
    "kpp": "КПП (9 цифр или пусто для ИП)",
    "bic": "БИК банка (9 цифр)",
    "account": "расчётный счёт (20 цифр)",
    "amount": "сумма к оплате числом",
    "vat": "сумма НДС числом или 0 / без НДС",
    "subject": "назначение платежа / предмет",
    "pay_by": "оплатить до YYYY-MM-DD если указано",
}

EXTRACT_PROMPT = """Ты извлекаешь реквизиты из текста российского счёта или платёжки.
Ответь ТОЛЬКО валидным JSON-объектом со ключами:
""" + json.dumps(EXTRACT_SCHEMA, ensure_ascii=False, indent=2) + """

Правила:
- Пустые неизвестные поля — пустая строка "".
- ИНН/КПП/БИК/р/с — только цифры без пробелов.
- amount и vat — числа без валюты (точка как разделитель).
- Не выдумывай значения, которых нет в тексте.

Текст документа:
"""


async def _ocr_via_worker(file_path: str) -> dict:
    """Вызов OCR-сервиса по shared volume path."""
    url = f"{settings.ocr_base_url.rstrip('/')}/ocr/path"
    async with httpx.AsyncClient(timeout=settings.ocr_timeout_sec) as client:
        r = await client.post(url, json={"path": file_path})
        r.raise_for_status()
        data = r.json()
        return {
            "mode": data.get("mode") or data.get("engine") or "ocr",
            "text": data.get("text") or "",
            "char_count": data.get("char_count") or 0,
            "engine": data.get("engine"),
        }


async def _ollama_available() -> bool:
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            r = await client.get(f"{settings.ollama_base_url}/api/tags")
            return r.status_code == 200
    except Exception:
        return False


def _parse_json_loose(raw: str) -> dict | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        m = re.search(r"\{[\s\S]*\}", raw)
        if not m:
            return None
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            return None


async def _ollama_extract(text: str) -> dict | None:
    payload = {
        "model": settings.ollama_model,
        "prompt": EXTRACT_PROMPT + text[:8000],
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.1},
    }
    try:
        async with httpx.AsyncClient(timeout=180.0) as client:
            r = await client.post(f"{settings.ollama_base_url}/api/generate", json=payload)
            r.raise_for_status()
            raw = r.json().get("response", "{}")
            return _parse_json_loose(raw)
    except Exception as exc:
        log.warning("ollama extract failed: %s", exc)
        return None


def _normalize_fields(raw: dict, filename: str) -> dict:
    fields = {k: None for k in FIELD_KEYS}
    fields["source_filename"] = filename

    for key in FIELD_KEYS:
        val = raw.get(key)
        if val is None or val == "":
            continue
        fields[key] = str(val).strip() if not isinstance(val, (int, float)) else val

    # Нормализация идентификаторов
    fields["inn"] = normalize_inn(fields.get("inn"))
    fields["kpp"] = normalize_kpp(fields.get("kpp"))
    fields["bic"] = normalize_bic(fields.get("bic"))
    fields["account"] = normalize_account(fields.get("account"))

    amt = normalize_amount(fields.get("amount"))
    fields["amount"] = amt

    vat = fields.get("vat")
    if vat is not None and str(vat).strip() != "":
        vat_n = normalize_amount(vat)
        fields["vat"] = vat_n if vat_n is not None else str(vat).strip()
    else:
        fields["vat"] = None

    # counterparty_name ← payee если пусто
    if not fields.get("counterparty_name") and fields.get("payee_name"):
        fields["counterparty_name"] = fields["payee_name"]
    if not fields.get("payee_name") and fields.get("counterparty_name"):
        fields["payee_name"] = fields["counterparty_name"]

    if not fields.get("subject"):
        fields["subject"] = Path(filename).stem[:120]

    return fields


async def extract_fields(file_path: str) -> dict:
    path = Path(file_path)
    ocr_meta: dict = {"mode": "error", "text": "", "char_count": 0}
    mode = "ocr_error"

    try:
        ocr_meta = await _ocr_via_worker(str(path))
        mode = ocr_meta.get("mode") or "ocr"
    except Exception as exc:
        log.warning("OCR worker failed: %s", exc)
        ocr_meta = {
            "mode": "ocr_unavailable",
            "text": f"[OCR unavailable] {path.name}\n{exc}",
            "char_count": 0,
            "error": str(exc),
        }
        mode = "ocr_unavailable"

    ocr_text = ocr_meta.get("text") or ""
    fields = _normalize_fields({}, path.name)

    llm_used = False
    if ocr_text.strip() and await _ollama_available():
        llm = await _ollama_extract(ocr_text)
        if llm:
            llm_used = True
            fields = _normalize_fields(llm, path.name)
            mode = f"{mode}+ollama"
    elif not ocr_text.strip():
        mode = f"{mode}_empty"

    if not llm_used and ocr_text.strip():
        mode = f"{mode}_no_llm"

    confidence = field_confidence(fields)
    # Пустой OCR → всегда HITL
    if ocr_meta.get("char_count", 0) < 40 or mode.startswith("ocr_unavailable"):
        confidence["needs_hitl"] = True
        confidence["score"] = min(confidence["score"], 0.2)

    return {
        "mode": mode,
        "ollama_model": settings.ollama_model,
        "ocr_engine": ocr_meta.get("engine") or ocr_meta.get("mode"),
        "ocr_text_preview": ocr_text[:1200],
        "ocr_char_count": ocr_meta.get("char_count", len(ocr_text)),
        "fields": fields,
        "confidence": confidence,
    }
