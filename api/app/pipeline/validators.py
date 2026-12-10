"""Нормализация и валидация реквизитов РФ (ИНН, БИК, р/с, сумма)."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation


def _digits(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\D", "", str(value))


def inn_checksum_ok(inn: str | None) -> bool:
    """Контрольная сумма ИНН юрлица (10) / физлица/ИП (12)."""
    digits = _digits(inn)
    if len(digits) == 10:
        coeffs = (2, 4, 10, 3, 5, 9, 4, 6, 8)
        s = sum(int(digits[i]) * coeffs[i] for i in range(9)) % 11 % 10
        return s == int(digits[9])
    if len(digits) == 12:
        c1 = (7, 2, 4, 10, 3, 5, 9, 4, 6, 8)
        c2 = (3, 7, 2, 4, 10, 3, 5, 9, 4, 6, 8)
        n11 = sum(int(digits[i]) * c1[i] for i in range(10)) % 11 % 10
        n12 = sum(int(digits[i]) * c2[i] for i in range(11)) % 11 % 10
        return n11 == int(digits[10]) and n12 == int(digits[11])
    return False


def validate_inn(inn: str | None) -> bool:
    digits = _digits(inn)
    if len(digits) not in (10, 12):
        return False
    return inn_checksum_ok(digits)


def validate_kpp(kpp: str | None) -> bool:
    digits = _digits(kpp)
    if not digits:
        return True
    return len(digits) == 9


def validate_bic(bic: str | None) -> bool:
    digits = _digits(bic)
    # БИК РФ: 9 цифр, обычно начинается с 04
    return len(digits) == 9


def account_key_ok(account: str | None, bic: str | None) -> bool:
    """Ключ р/с по БИК (ЦБ РФ): веса 7,1,3… по (последние 3 БИК + 20 цифр счёта)."""
    acc = _digits(account)
    b = _digits(bic)
    if len(acc) != 20 or len(b) != 9:
        return False
    check = b[-3:] + acc
    weights = (7, 1, 3) * 8  # 24, берём 23
    s = sum(int(check[i]) * weights[i] for i in range(23))
    return s % 10 == 0


def validate_account(account: str | None, bic: str | None = None) -> bool:
    digits = _digits(account)
    if len(digits) != 20:
        return False
    if bic and _digits(bic):
        return account_key_ok(digits, bic)
    return True


def validate_amount(amount: str | float | int | None) -> bool:
    if amount is None or amount == "":
        return False
    try:
        raw = str(amount).replace(" ", "").replace("\u00a0", "").replace(",", ".")
        raw = re.sub(r"[^\d.\-]", "", raw)
        value = Decimal(raw)
        return value > 0
    except (InvalidOperation, ValueError):
        return False


def normalize_amount(amount: str | float | int | None) -> float | None:
    if not validate_amount(amount):
        return None
    raw = str(amount).replace(" ", "").replace("\u00a0", "").replace(",", ".")
    raw = re.sub(r"[^\d.\-]", "", raw)
    return float(Decimal(raw))


def normalize_inn(inn: str | None) -> str | None:
    digits = _digits(inn)
    return digits or None


def normalize_bic(bic: str | None) -> str | None:
    digits = _digits(bic)
    return digits or None


def normalize_account(account: str | None) -> str | None:
    digits = _digits(account)
    return digits or None


def normalize_kpp(kpp: str | None) -> str | None:
    digits = _digits(kpp)
    return digits or None


# Порог авто-утверждения без HITL (все hard-поля + checksums)
AUTO_APPROVE_SCORE = 1.0


def field_confidence(fields: dict) -> dict:
    """
    Score отражает валидации (длина + checksum ИНН + ключ р/с при наличии БИК).
    needs_hitl=False только при полном прохождении hard-проверок (auto-approve).
    """
    inn = fields.get("inn")
    bic = fields.get("bic")
    account = fields.get("account")

    inn_len_ok = len(_digits(inn)) in (10, 12)
    inn_cs_ok = inn_checksum_ok(inn) if inn_len_ok else False
    bic_ok = validate_bic(bic)
    acc_len_ok = len(_digits(account)) == 20
    acc_key = account_key_ok(account, bic) if acc_len_ok and bic_ok else False
    # Без БИК ключ не считаем — account «мягко» ок по длине
    account_ok = acc_key if (acc_len_ok and bic_ok) else acc_len_ok

    checks = {
        "inn": inn_cs_ok,
        "inn_length": inn_len_ok,
        "inn_checksum": inn_cs_ok,
        "bic": bic_ok,
        "account": account_ok,
        "account_length": acc_len_ok,
        "account_key": acc_key if (acc_len_ok and bic_ok) else None,
        "amount": validate_amount(fields.get("amount")),
        "invoice_number": bool(str(fields.get("invoice_number") or "").strip()),
        "payee_name": bool(
            str(fields.get("payee_name") or fields.get("counterparty_name") or "").strip()
        ),
        "kpp": validate_kpp(fields.get("kpp")),
    }

    hard_keys = ("inn", "bic", "account", "amount", "invoice_number", "payee_name")
    hard_ok = sum(1 for k in hard_keys if checks.get(k))
    score = round(hard_ok / len(hard_keys), 2)

    # Бонус/штраф за checksum: без валидного ИНН не авто-апрувим
    needs_hitl = hard_ok < len(hard_keys) or score < AUTO_APPROVE_SCORE or not inn_cs_ok
    # Если БИК+р/с есть, но ключ не сходится — HITL
    if acc_len_ok and bic_ok and not acc_key:
        needs_hitl = True
        score = min(score, 0.83)

    return {
        "checks": checks,
        "score": score,
        "needs_hitl": needs_hitl,
        "auto_approve": not needs_hitl,
    }
