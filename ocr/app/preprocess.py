"""Предобработка сканов для Tesseract: DPI, deskew, контраст."""

from __future__ import annotations

import cv2
import numpy as np
from PIL import Image


def pil_to_bgr(img: Image.Image) -> np.ndarray:
    rgb = np.array(img.convert("RGB"))
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def _deskew(gray: np.ndarray) -> np.ndarray:
    """Оценка угла по minAreaRect на инвертированных пикселях текста."""
    h, w = gray.shape[:2]
    if h < 40 or w < 40:
        return gray
    # Бинаризация для оценки угла (не финальная)
    blur = cv2.GaussianBlur(gray, (3, 3), 0)
    bw = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
    coords = np.column_stack(np.where(bw > 0))
    if coords.shape[0] < 200:
        return gray
    # Ограничиваем выборку — CPU-friendly
    if coords.shape[0] > 40000:
        coords = coords[:: coords.shape[0] // 40000]
    rect = cv2.minAreaRect(coords)
    angle = rect[-1]
    if angle < -45:
        angle = 90 + angle
    # Игнорируем шум < 0.4° и слишком сильный наклон
    if abs(angle) < 0.4 or abs(angle) > 15:
        return gray
    M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(
        gray,
        M,
        (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )


def enhance_for_ocr(bgr: np.ndarray, target_min_side: int = 1600) -> np.ndarray:
    """
    Пайплайн: upscale при мелком скане → grayscale → deskew → denoise → CLAHE.
    Без жёсткого threshold (Tesseract лучше на grayscale с контрастом).
    """
    if bgr is None or bgr.size == 0:
        return bgr

    h, w = bgr.shape[:2]
    min_side = min(h, w)
    max_side = max(h, w)

    # Мелкие сканы — поднимаем до ~1600 по короткой стороне (~200–300 dpi эквивалент)
    if min_side < target_min_side:
        scale = target_min_side / min_side
        # Не раздуваем сверх ~3200 длинной стороны
        if max_side * scale > 3200:
            scale = 3200 / max_side
        if scale > 1.05:
            bgr = cv2.resize(
                bgr,
                (int(w * scale), int(h * scale)),
                interpolation=cv2.INTER_CUBIC,
            )
    else:
        # Ограничиваем длинную сторону ~2800 px (CPU-friendly на Lenovo)
        max_cap = 2800
        if max_side > max_cap:
            scale = max_cap / max_side
            bgr = cv2.resize(
                bgr,
                (int(w * scale), int(h * scale)),
                interpolation=cv2.INTER_AREA,
            )

    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    gray = _deskew(gray)
    den = cv2.fastNlMeansDenoising(gray, None, h=7, templateWindowSize=7, searchWindowSize=21)
    clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
    enh = clahe.apply(den)
    # Лёгкая резкость
    blur = cv2.GaussianBlur(enh, (0, 0), 1.0)
    sharp = cv2.addWeighted(enh, 1.4, blur, -0.4, 0)
    return cv2.cvtColor(sharp, cv2.COLOR_GRAY2BGR)
