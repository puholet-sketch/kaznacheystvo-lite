"""Распознавание: OCR worker → regex-heuristics → Ollama JSON → валидация."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import httpx

from app.config import settings
from app.pipeline.validators import (
    field_confidence,
    inn_checksum_ok,
    normalize_account,
    normalize_amount,
    normalize_bic,
    normalize_inn,
    normalize_kpp,
    validate_account,
    validate_bic,
    validate_inn,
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

FEW_SHOT = """
Пример 1 (вход → JSON):
Текст: Счёт на оплату № 145 от 12.03.2025 ООО «Альфа» ИНН 7707083893 КПП 770701001
БИК 044525225 р/с 40702810900000000001 Итого к оплате: 125 000,50 руб. НДС 20% 20 833,42
→
{"invoice_number":"145","invoice_date":"2025-03-12","payer_name":"","payee_name":"ООО «Альфа»","counterparty_name":"ООО «Альфа»","inn":"7707083893","kpp":"770701001","bic":"044525225","account":"40702810900000000001","amount":125000.50,"vat":20833.42,"subject":"Оплата по счёту 145","pay_by":""}

Пример 2:
Текст: Счет №СФ-88 от 01.02.2024 ИП Иванов И.И. ИНН 500100732259 Без НДС
Сумма: 15 000.00 БИК 044525974 Счет 40802810400000000002
→
{"invoice_number":"СФ-88","invoice_date":"2024-02-01","payer_name":"","payee_name":"ИП Иванов И.И.","counterparty_name":"ИП Иванов И.И.","inn":"500100732259","kpp":"","bic":"044525974","account":"40802810400000000002","amount":15000.00,"vat":0,"subject":"Оплата по счёту СФ-88","pay_by":""}
"""

EXTRACT_PROMPT = f"""Ты извлекаешь реквизиты из текста российского счёта или платёжного документа.
Ответь ТОЛЬКО валидным JSON-объектом со ключами:
{json.dumps(EXTRACT_SCHEMA, ensure_ascii=False, indent=2)}

Правила:
- Пустые неизвестные поля — пустая строка "".
- ИНН/КПП/БИК/р/с — только цифры без пробелов и дефисов.
- amount и vat — числа без валюты (точка как разделитель).
- Даты → YYYY-MM-DD.
- Не выдумывай значения, которых нет в тексте.
- counterparty_name обычно совпадает с payee_name (поставщик/получатель).
- «Итого», «К оплате», «Всего к оплате» — приоритетнее промежуточных сумм для amount.

{FEW_SHOT}

Текст документа:
"""


def _parse_ru_date(raw: str) -> str | None:
    raw = (raw or "").strip()
    m = re.search(r"(\d{1,2})[./](\d{1,2})[./](\d{2,4})", raw)
    if not m:
        m = re.search(r"(\d{4})-(\d{2})-(\d{2})", raw)
        if m:
            return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
        return None
    d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if y < 100:
        y += 2000
    try:
        return f"{y:04d}-{mo:02d}-{d:02d}"
    except Exception:
        return None


def heuristic_fields_from_text(text: str) -> dict:
    """Regex-fallback: ИНН / БИК / р/с / сумма / № счёта / даты из OCR-текста."""
    out: dict = {}
    if not text:
        return out
    t = text.replace("\u00a0", " ")

    # ИНН с меткой
    for m in re.finditer(
        r"(?:ИНН|инн)[:\s№#]*(\d{10}|\d{12})\b", t, flags=re.IGNORECASE
    ):
        cand = m.group(1)
        if inn_checksum_ok(cand):
            out["inn"] = cand
            break
    if not out.get("inn"):
        # Любые 10/12 цифр с валидной КС (осторожно — берём первый валидный)
        for m in re.finditer(r"\b(\d{12}|\d{10})\b", t):
            cand = m.group(1)
            if inn_checksum_ok(cand):
                out["inn"] = cand
                break

    # КПП
    m = re.search(r"(?:КПП|кпп)[:\s№#]*(\d{9})\b", t, flags=re.IGNORECASE)
    if m:
        out["kpp"] = m.group(1)

    # БИК
    m = re.search(r"(?:БИК|бик|BIK|BIC)[:\s№#]*(\d{9})\b", t, flags=re.IGNORECASE)
    if m:
        out["bic"] = m.group(1)
    elif not out.get("bic"):
        for m in re.finditer(r"\b(04\d{7})\b", t):
            out["bic"] = m.group(1)
            break

    # Р/с 20 цифр
    m = re.search(
        r"(?:р/?с|расчетн\w*\s+счет|сч[её]т(?:\s+получателя)?)[:\s№#]*(\d{20})\b",
        t,
        flags=re.IGNORECASE,
    )
    if m:
        out["account"] = m.group(1)
    else:
        for m in re.finditer(r"\b(\d{20})\b", t):
            out["account"] = m.group(1)
            break

    # Сумма: «Итого», «К оплате», «Всего»
    amt_patterns = [
        r"(?:итого\s+к\s+оплате|всего\s+к\s+оплате|к\s+оплате|итого|сумма)[:\s]*"
        r"(\d{1,3}(?:[ \u00a0]\d{3})*(?:[.,]\d{1,2})?|\d+[.,]\d{1,2}|\d+)\s*(?:руб|₽|RUB)?",
        r"(\d{1,3}(?:[ \u00a0]\d{3})+[.,]\d{2})\s*(?:руб|₽)?",
    ]
    for pat in amt_patterns:
        m = re.search(pat, t, flags=re.IGNORECASE)
        if m:
            amt = normalize_amount(m.group(1))
            if amt is not None:
                out["amount"] = amt
                break

    # № счёта
    m = re.search(
        r"(?:сч[её]т(?:\s+на\s+оплату)?|счет|invoice)\s*(?:№|N|№|#)?\s*([A-Za-zА-Яа-я0-9\-/]+)",
        t,
        flags=re.IGNORECASE,
    )
    if m:
        num = m.group(1).strip(" .,:;")
        if num and num.lower() not in {"на", "от", "№"}:
            out["invoice_number"] = num

    # Дата счёта рядом с «от»
    m = re.search(
        r"(?:от|дата)[:\s]*(\d{1,2}[./]\d{1,2}[./]\d{2,4}|\d{4}-\d{2}-\d{2})",
        t,
        flags=re.IGNORECASE,
    )
    if m:
        d = _parse_ru_date(m.group(1))
        if d:
            out["invoice_date"] = d

    m = re.search(
        r"(?:оплатить\s+до|срок\s+оплаты|платить\s+до)[:\s]*"
        r"(\d{1,2}[./]\d{1,2}[./]\d{2,4}|\d{4}-\d{2}-\d{2})",
        t,
        flags=re.IGNORECASE,
    )
    if m:
        d = _parse_ru_date(m.group(1))
        if d:
            out["pay_by"] = d

    # Получатель / поставщик
    m = re.search(
        r"(?:поставщик|получатель|исполнитель|продавец)\s*[:\-–]?\s*"
        r"((?:ООО|АО|ПАО|ИП|ЗАО|НАО)[^\n]{3,80})",
        t,
        flags=re.IGNORECASE,
    )
    if m:
        name = re.sub(r"\s+", " ", m.group(1)).strip(" .,;:")
        out["payee_name"] = name[:160]
        out["counterparty_name"] = name[:160]

    return out


def _merge_fields(primary: dict, fallback: dict) -> dict:
    """Заполняем пустые из regex; для ИНН/БИК/р/с предпочитаем валидный regex, если LLM кривой."""
    merged = dict(primary)
    for k, v in fallback.items():
        if v is None or v == "":
            continue
        cur = merged.get(k)
        empty = cur is None or cur == ""
        if empty:
            merged[k] = v
            continue
        if k == "inn" and not validate_inn(cur) and validate_inn(v):
            merged[k] = v
        elif k == "bic" and not validate_bic(cur) and validate_bic(v):
            merged[k] = v
        elif k == "account" and not validate_account(cur, merged.get("bic")) and validate_account(
            v, merged.get("bic") or fallback.get("bic")
        ):
            merged[k] = v
        elif k == "amount" and not normalize_amount(cur) and normalize_amount(v):
            merged[k] = v
    return merged


async def _ocr_via_worker(file_path: str) -> dict:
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
        "prompt": EXTRACT_PROMPT + text[:7500],
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.05, "num_predict": 512},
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

    if not fields.get("counterparty_name") and fields.get("payee_name"):
        fields["counterparty_name"] = fields["payee_name"]
    if not fields.get("payee_name") and fields.get("counterparty_name"):
        fields["payee_name"] = fields["counterparty_name"]

    # Даты из LLM иногда в RU-формате
    for dk in ("invoice_date", "pay_by"):
        v = fields.get(dk)
        if v and not re.match(r"^\d{4}-\d{2}-\d{2}$", str(v)):
            parsed = _parse_ru_date(str(v))
            if parsed:
                fields[dk] = parsed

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
    heuristics = heuristic_fields_from_text(ocr_text)
    fields = _normalize_fields(heuristics, path.name)

    llm_used = False
    if ocr_text.strip() and await _ollama_available():
        llm = await _ollama_extract(ocr_text)
        if llm:
            llm_used = True
            llm_fields = _normalize_fields(llm, path.name)
            # LLM primary, regex fills gaps / fixes bad IDs
            merged_raw = _merge_fields(llm_fields, heuristics)
            fields = _normalize_fields(merged_raw, path.name)
            mode = f"{mode}+ollama+heuristics"
    elif not ocr_text.strip():
        mode = f"{mode}_empty"
    else:
        mode = f"{mode}+heuristics_only"

    if not llm_used and ocr_text.strip():
        mode = mode if "heuristics" in mode else f"{mode}_no_llm"

    confidence = field_confidence(fields)
    if ocr_meta.get("char_count", 0) < 40 or mode.startswith("ocr_unavailable"):
        confidence["needs_hitl"] = True
        confidence["auto_approve"] = False
        confidence["score"] = min(confidence["score"], 0.2)

    return {
        "mode": mode,
        "ollama_model": settings.ollama_model,
        "ocr_engine": ocr_meta.get("engine") or ocr_meta.get("mode"),
        "ocr_text_preview": ocr_text[:1200],
        "ocr_char_count": ocr_meta.get("char_count", len(ocr_text)),
        "heuristics_hit": sorted(heuristics.keys()),
        "fields": fields,
        "confidence": confidence,
    }
