from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

RequestStatus = Literal[
    "draft", "needs_review", "approved", "to_pay", "paid", "rejected"
]


class RequestCreate(BaseModel):
    applicant: str | None = None
    subject: str | None = None
    organization_id: str | None = None
    organization_name: str | None = None
    counterparty_id: str | None = None
    counterparty_name: str | None = None
    cost_article_id: str | None = None
    cost_article_code: str | None = None
    cost_article_title: str | None = None
    invoice_number: str | None = None
    invoice_date: date | None = None
    pay_by: date | None = None
    amount: float | None = None
    pay_from_account_id: str | None = None
    pay_from_label: str | None = None
    paid: bool = False
    paid_at: date | None = None
    approved: bool = False
    is_template: bool = False
    send_to_payment: bool = False
    source_file: str | None = None
    attachment_path: str | None = None
    ocr_json: dict[str, Any] | None = None
    status: RequestStatus = "draft"
    job_id: str | None = None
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
    organization_id: str | None = None
    organization_name: str | None = None
    counterparty_id: str | None = None
    counterparty_name: str | None = None
    cost_article_id: str | None = None
    cost_article_code: str | None = None
    cost_article_title: str | None = None
    invoice_number: str | None = None
    invoice_date: date | None = None
    pay_by: date | None = None
    amount: float | None = None
    pay_from_account_id: str | None = None
    pay_from_label: str | None = None
    paid: bool | None = None
    paid_at: date | None = None
    approved: bool | None = None
    is_template: bool | None = None
    send_to_payment: bool | None = None
    status: RequestStatus | None = None
    ocr_json: dict[str, Any] | None = None


class StatusChange(BaseModel):
    status: RequestStatus
    note: str | None = None


class HitlConfirm(BaseModel):
    fields: dict[str, Any] = Field(default_factory=dict)
    applicant: str | None = "HITL"
    create_request: bool = True
    organization_id: str | None = None


class HitlReject(BaseModel):
    reason: str | None = None


class HitlBulkConfirm(BaseModel):
    job_ids: list[str]
    applicant: str | None = "HITL"
    organization_id: str | None = None
    only_high_confidence: bool = True


class HitlBulkReject(BaseModel):
    job_ids: list[str]
    reason: str | None = "пакетное отклонение"


class OrganizationIn(BaseModel):
    name: str
    color: str = "#0D7377"
    inn: str | None = None
    kpp: str | None = None
    director_name: str | None = None
    finance_director_name: str | None = None
    is_active: bool = True


class BankAccountIn(BaseModel):
    organization_id: str
    label: str
    account_number: str
    bic: str | None = None
    bank_name: str | None = None
    balance: float = 0
    currency: str = "RUB"
    corr_account: str | None = None
    is_active: bool = True


class BankAccountUpdate(BaseModel):
    label: str | None = None
    account_number: str | None = None
    bic: str | None = None
    bank_name: str | None = None
    balance: float | None = None
    currency: str | None = None
    corr_account: str | None = None
    is_active: bool | None = None


class CounterpartyIn(BaseModel):
    name: str
    inn: str | None = None
    kpp: str | None = None
    bic: str | None = None
    account: str | None = None
    bank_name: str | None = None
    notes: str | None = None
    is_active: bool = True


class ArticleIn(BaseModel):
    code: str
    title: str
    is_active: bool = True


class SheetCreate(BaseModel):
    title: str | None = None
    organization_id: str | None = None
    sheet_date: date | None = None
    request_ids: list[str] | None = None
    created_by: str | None = "UI"
    include_attachments: bool = True
