from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

# DejaVu — кириллица (пакет fonts-dejavu-core в Docker)
_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]


def _register_fonts() -> tuple[str, str]:
    regular = "Helvetica"
    bold = "Helvetica-Bold"
    reg_path = next((p for p in _FONT_CANDIDATES if Path(p).exists() and "Bold" not in p and "bd" not in p.lower()), None)
    bold_path = next((p for p in _FONT_CANDIDATES if Path(p).exists() and ("Bold" in p or "bd" in p.lower())), None)
    if reg_path:
        pdfmetrics.registerFont(TTFont("DejaVu", reg_path))
        regular = "DejaVu"
    if bold_path:
        pdfmetrics.registerFont(TTFont("DejaVu-Bold", bold_path))
        bold = "DejaVu-Bold"
    elif reg_path:
        bold = "DejaVu"
    return regular, bold


def _fmt_money(v: Any) -> str:
    try:
        n = float(v or 0)
    except (TypeError, ValueError):
        return "—"
    s = f"{n:,.2f}".replace(",", " ").replace(".", ",")
    return s


def _fmt_date(v: Any) -> str:
    if v is None or v == "":
        return "—"
    if isinstance(v, datetime):
        return v.strftime("%d.%m.%Y")
    if isinstance(v, date):
        return v.strftime("%d.%m.%Y")
    s = str(v)[:10]
    try:
        return date.fromisoformat(s).strftime("%d.%m.%Y")
    except ValueError:
        return str(v)


def build_payment_sheet_pdf(
    sheet: dict,
    items: list[dict],
    accounts: list[dict],
    out_path: str | Path,
) -> Path:
    """Платёжная ведомость по образцу БТ (группировка по счетам)."""
    regular, bold = _register_fonts()
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "TitleRu",
        parent=styles["Normal"],
        fontName=bold,
        fontSize=12,
        alignment=TA_LEFT,
        spaceAfter=2 * mm,
    )
    org_style = ParagraphStyle(
        "OrgRu",
        parent=styles["Normal"],
        fontName=bold,
        fontSize=11,
        alignment=TA_CENTER,
        spaceAfter=2 * mm,
    )
    small = ParagraphStyle(
        "SmallRu",
        parent=styles["Normal"],
        fontName=regular,
        fontSize=8,
        leading=10,
    )
    small_bold = ParagraphStyle(
        "SmallBoldRu",
        parent=styles["Normal"],
        fontName=bold,
        fontSize=8,
        leading=10,
    )
    right_small = ParagraphStyle(
        "RightSmall",
        parent=small,
        alignment=TA_RIGHT,
    )

    doc = SimpleDocTemplate(
        str(out),
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=10 * mm,
        bottomMargin=10 * mm,
    )

    story: list[Any] = []
    sheet_date = _fmt_date(sheet.get("sheet_date"))
    org_name = sheet.get("organization_name") or "Организация"
    director = sheet.get("director_name") or ""
    fin_dir = sheet.get("finance_director_name") or ""

    header = Table(
        [
            [
                Paragraph(f"Платежная ведомость на {sheet_date} г.", title_style),
                Paragraph(org_name, org_style),
                Paragraph(
                    f"Утверждаю<br/>Генеральный директор<br/>_______________ / {director} /",
                    right_small,
                ),
            ]
        ],
        colWidths=[90 * mm, 100 * mm, 80 * mm],
    )
    header.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (1, 0), (1, 0), "CENTER"),
            ]
        )
    )
    story.append(header)
    story.append(Spacer(1, 4 * mm))
    story.append(
        Paragraph(
            f"Ведомость № {sheet.get('number')} · {sheet.get('title') or ''}",
            small,
        )
    )
    story.append(Spacer(1, 3 * mm))

    # group items by pay_from_account_id / label
    by_acc: dict[str, list[dict]] = {}
    for it in items:
        key = str(it.get("pay_from_account_id") or it.get("pay_from_label") or "без_счета")
        by_acc.setdefault(key, []).append(it)

    acc_map = {str(a["id"]): a for a in accounts}

    headers = [
        "№ п/п",
        "№ заявки",
        "№ счета",
        "Дата счета",
        "Контрагент",
        "Сумма платежа",
        "Предмет счета",
        "Оплатить ДО",
    ]

    grand_total = 0.0
    for key, group in by_acc.items():
        acc = acc_map.get(key)
        label = (
            (acc.get("bank_name") or acc.get("label") or "Счёт")
            if acc
            else (group[0].get("pay_from_label") or "Счёт не указан")
        )
        account_number = (acc.get("account_number") if acc else "") or ""
        balance = float(acc.get("balance") or 0) if acc else 0.0
        expenses = sum(float(x.get("amount") or 0) for x in group)
        grand_total += expenses
        closing = balance - expenses

        story.append(
            Paragraph(
                f"<b>{label}</b>  {account_number}",
                small_bold,
            )
        )
        story.append(Paragraph(f"Остаток на начало: {_fmt_money(balance)} руб.", small))
        story.append(Spacer(1, 1.5 * mm))

        rows = [headers]
        for i, it in enumerate(group, 1):
            rows.append(
                [
                    str(i),
                    str(it.get("request_number") or "—"),
                    str(it.get("invoice_number") or "—"),
                    _fmt_date(it.get("invoice_date")),
                    Paragraph(str(it.get("counterparty_name") or "—"), small),
                    _fmt_money(it.get("amount")),
                    Paragraph(str(it.get("subject") or "—")[:120], small),
                    _fmt_date(it.get("pay_by")),
                ]
            )

        col_w = [12 * mm, 18 * mm, 28 * mm, 22 * mm, 55 * mm, 28 * mm, 70 * mm, 22 * mm]
        t = Table(rows, colWidths=col_w, repeatRows=1)
        t.setStyle(
            TableStyle(
                [
                    ("FONTNAME", (0, 0), (-1, 0), bold),
                    ("FONTNAME", (0, 1), (-1, -1), regular),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F2F2F2")),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#999999")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("ALIGN", (5, 1), (5, -1), "RIGHT"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 3),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        story.append(t)
        story.append(Spacer(1, 1.5 * mm))
        story.append(
            Paragraph(
                f"Итого расход: {_fmt_money(expenses)} · "
                f"Остаток после оплат: {_fmt_money(closing)} руб.",
                small_bold,
            )
        )
        story.append(Spacer(1, 4 * mm))

    story.append(Paragraph(f"<b>Итого по ведомости: {_fmt_money(grand_total)} руб.</b>", small_bold))
    story.append(Spacer(1, 8 * mm))
    story.append(
        Paragraph(
            f"Согласовано<br/>Финансовый директор<br/>_______________ / {fin_dir} /",
            small,
        )
    )

    doc.build(story)
    return out


def merge_pdfs(main_pdf: Path, attachments: list[Path], out_path: Path) -> Path:
    """Склеить ведомость + PDF-вложения заявок."""
    try:
        from pypdf import PdfReader, PdfWriter
    except ImportError:
        return main_pdf

    writer = PdfWriter()
    for path in [main_pdf, *attachments]:
        if not path.exists() or path.suffix.lower() != ".pdf":
            continue
        try:
            reader = PdfReader(str(path))
            for page in reader.pages:
                writer.add_page(page)
        except Exception:
            continue
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("wb") as f:
        writer.write(f)
    return out_path
