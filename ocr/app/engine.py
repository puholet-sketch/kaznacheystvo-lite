"""Извлечение текста: цифровой PDF → pdfplumber; иначе Tesseract (rus+eng)."""

from __future__ import annotations

import logging
from pathlib import Path

import fitz  # pymupdf
import pdfplumber
import pytesseract
from PIL import Image

from app.preprocess import enhance_for_ocr, pil_to_bgr

log = logging.getLogger("kazna.ocr")

TESS_LANG = "rus+eng"
# ~216 dpi (Matrix 3.0) — баланс качество/CPU на Lenovo
PDF_RENDER_SCALE = 3.0
# Порог: если pdfplumber дал достаточно алфавитного текста — не гоняем Tesseract
DIGITAL_TEXT_MIN_CHARS = 60


def _digital_pdf_text(path: Path) -> str:
    chunks: list[str] = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[:8]:
            t = page.extract_text() or ""
            if t.strip():
                chunks.append(t.strip())
    return "\n\n".join(chunks).strip()


def _alpha_ratio(text: str) -> float:
    if not text:
        return 0.0
    alpha = sum(1 for ch in text if ch.isalpha())
    return alpha / max(len(text), 1)


def _pdf_to_images(path: Path, max_pages: int = 4) -> list[Image.Image]:
    doc = fitz.open(path)
    images: list[Image.Image] = []
    for i, page in enumerate(doc):
        if i >= max_pages:
            break
        mat = fitz.Matrix(PDF_RENDER_SCALE, PDF_RENDER_SCALE)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        images.append(img)
    doc.close()
    return images


def _ocr_image(img: Image.Image) -> str:
    import cv2

    bgr = enhance_for_ocr(pil_to_bgr(img))
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    pil = Image.fromarray(rgb)
    # PSM 6 — блок текста; для счетов обычно лучше, чем 3/4
    text = pytesseract.image_to_string(pil, lang=TESS_LANG, config="--oem 1 --psm 6")
    return (text or "").strip()


def extract_text(file_path: str) -> dict:
    path = Path(file_path)
    suffix = path.suffix.lower()
    mode = "empty"
    text = ""

    if suffix == ".pdf":
        digital = _digital_pdf_text(path)
        # Предпочитаем цифровой текст: достаточно символов + заметная доля букв
        if (
            len(digital) >= DIGITAL_TEXT_MIN_CHARS
            and _alpha_ratio(digital) >= 0.08
            and any(ch.isalpha() for ch in digital)
        ):
            text = digital
            mode = "pdf_text"
        else:
            parts: list[str] = []
            for img in _pdf_to_images(path):
                parts.append(_ocr_image(img))
            text = "\n\n".join(p for p in parts if p).strip()
            mode = "pdf_tesseract"
            # Если OCR пустой, а pdfplumber хоть что-то дал — fallback
            if len(text) < 40 and digital:
                text = digital
                mode = "pdf_text_fallback"
    elif suffix in {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}:
        img = Image.open(path)
        text = _ocr_image(img)
        mode = "image_tesseract"
    else:
        try:
            img = Image.open(path)
            text = _ocr_image(img)
            mode = "image_tesseract"
        except Exception as exc:
            raise ValueError(f"unsupported file type: {suffix or 'unknown'} ({exc})") from exc

    return {
        "mode": mode,
        "text": text,
        "char_count": len(text),
        "engine": "tesseract-rus+eng" if "tesseract" in mode else mode,
    }


def engine_ready() -> dict:
    try:
        ver = pytesseract.get_tesseract_version()
        langs = pytesseract.get_languages(config="")
        return {
            "tesseract": True,
            "version": str(ver),
            "langs": langs,
            "has_rus": "rus" in langs,
            "preprocess": "deskew+clahe+sharpen",
            "pdf_render_scale": PDF_RENDER_SCALE,
        }
    except Exception as exc:
        return {"tesseract": False, "error": str(exc)}
