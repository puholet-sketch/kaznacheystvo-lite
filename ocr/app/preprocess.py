"""Базовая предобработка сканов для OCR."""

from __future__ import annotations

import cv2
import numpy as np
from PIL import Image


def pil_to_bgr(img: Image.Image) -> np.ndarray:
    rgb = np.array(img.convert("RGB"))
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def enhance_for_ocr(bgr: np.ndarray) -> np.ndarray:
    """Лёгкий пайплайн: grayscale → denoise → adaptive threshold → back to BGR."""
    if bgr is None or bgr.size == 0:
        return bgr

    h, w = bgr.shape[:2]
    # Ограничиваем длинную сторону ~2200 px (CPU-friendly)
    max_side = 2200
    scale = min(1.0, max_side / max(h, w))
    if scale < 1.0:
        bgr = cv2.resize(bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)

    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    den = cv2.fastNlMeansDenoising(gray, None, h=8, templateWindowSize=7, searchWindowSize=21)
    # CLAHE повышает контраст текста на серых сканах
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enh = clahe.apply(den)
    return cv2.cvtColor(enh, cv2.COLOR_GRAY2BGR)
