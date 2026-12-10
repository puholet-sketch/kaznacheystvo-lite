import re
from decimal import Decimal, InvalidOperation


def validate_inn(inn: str | None) -> bool:
    if not inn:
        return False
    digits = re.sub(r"\D", "", inn)
    return len(digits) in (10, 12)


def validate_bic(bic: str | None) -> bool:
    if not bic:
        return False
    digits = re.sub(r"\D", "", bic)
    return len(digits) == 9


def validate_amount(amount: str | float | int | None) -> bool:
    if amount is None or amount == "":
        return False
    try:
        value = Decimal(str(amount).replace(" ", "").replace(",", "."))
        return value > 0
    except (InvalidOperation, ValueError):
        return False


def field_confidence(fields: dict) -> dict:
    checks = {
        "inn": validate_inn(fields.get("inn")),
        "bic": validate_bic(fields.get("bic")),
        "amount": validate_amount(fields.get("amount")),
        "invoice_number": bool(fields.get("invoice_number")),
        "counterparty_name": bool(fields.get("counterparty_name")),
    }
    ok = sum(1 for v in checks.values() if v)
    return {
        "checks": checks,
        "score": round(ok / max(len(checks), 1), 2),
        "needs_hitl": ok < len(checks),
    }
