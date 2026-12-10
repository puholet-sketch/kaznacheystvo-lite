from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel, Field


class RequestCreate(BaseModel):
    applicant: str | None = None
    subject: str | None = None
    counterparty_name: str | None = None
    invoice_number: str | None = None
    invoice_date: date | None = None
    pay_by: date | None = None
    amount: float | None = None
    source_file: str | None = None
    ocr_json: dict[str, Any] | None = None
    status: str = "draft"
    job_id: str | None = None
    # реквизиты из OCR (храним в ocr_json, дублируем ключевые)
    inn: str | None = None
    kpp: str | None = None
    bic: str | None = None
    account: str | None = None
    vat: float | str | None = None
    payer_name: str | None = None
    payee_name: str | None = None


class RequestUpdate(BaseModel):
    applicant: str | None = None
    subject: str | None = None
    counterparty_name: str | None = None
    invoice_number: str | None = None
    invoice_date: date | None = None
    pay_by: date | None = None
    amount: float | None = None
    status: str | None = None
    paid: bool | None = None
    approved: bool | None = None
    send_to_payment: bool | None = None
    ocr_json: dict[str, Any] | None = None


class HitlConfirm(BaseModel):
    fields: dict[str, Any] = Field(default_factory=dict)
    applicant: str | None = "HITL"
    create_request: bool = True


class HitlReject(BaseModel):
    reason: str | None = None
