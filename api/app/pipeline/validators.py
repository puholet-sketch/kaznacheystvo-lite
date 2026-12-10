import re
from decimal import Decimal, InvalidOperation


def _digits(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\D", "", str(value))


def validate_inn(inn: str | None) -> bool:
    digits = _digits(inn)
    return len(digits) in (10, 12)


def validate_kpp(kpp: str | None) -> bool:
    digits = _digits(kpp)
    # КПП опционален для ИП; если заполнен — 9 цифр
    if not digits:
        return True
    return len(digits) == 9


def validate_bic(bic: str | None) -> bool:
    digits = _digits(bic)
    return len(digits) == 9


def validate_account(account: str | None) -> bool:
    digits = _digits(account)
    return len(digits) == 20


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


def field_confidence(fields: dict) -> dict:
    """Обязательные для авто-заявки: ИНН, БИК, р/с, сумма, контрагент/получатель, №."""
    checks = {
        "inn": validate_inn(fields.get("inn")),
        "bic": validate_bic(fields.get("bic")),
        "account": validate_account(fields.get("account")),
        "amount": validate_amount(fields.get("amount")),
        "invoice_number": bool(str(fields.get("invoice_number") or "").strip()),
        "payee_name": bool(
            str(fields.get("payee_name") or fields.get("counterparty_name") or "").strip()
        ),
        "kpp": validate_kpp(fields.get("kpp")),
    }
    # КПП мягкий — не блокирует score целиком, но учитывается
    hard_keys = ("inn", "bic", "account", "amount", "invoice_number", "payee_name")
    hard_ok = sum(1 for k in hard_keys if checks[k])
    score = round(hard_ok / len(hard_keys), 2)
    needs_hitl = hard_ok < len(hard_keys) or score < 1.0
    return {
        "checks": checks,
        "score": score,
        "needs_hitl": needs_hitl,
    }
