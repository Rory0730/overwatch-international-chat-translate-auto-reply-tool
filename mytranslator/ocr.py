from __future__ import annotations

import os
import shutil
from pathlib import Path

from .utils import normalize_text


def _load_pil_modules():
    try:
        from PIL import ImageFilter, ImageOps  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "Pillow is required for OCR preprocessing. Install it with: pip install -r requirements.txt"
        ) from exc
    return ImageFilter, ImageOps


def _load_pytesseract():
    try:
        import pytesseract  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "pytesseract is required for OCR. Install it with: pip install -r requirements.txt"
        ) from exc
    return pytesseract


def set_tesseract_cmd(path: str) -> None:
    pytesseract = _load_pytesseract()
    pytesseract.pytesseract.tesseract_cmd = path


def resolve_tesseract_cmd(explicit_path: str | None = None) -> str | None:
    """Find a usable tesseract executable on Windows or via PATH."""
    candidates = []
    if explicit_path:
        candidates.append(explicit_path)

    env_path = os.getenv("TESSERACT_CMD")
    if env_path:
        candidates.append(env_path)

    path_on_system = shutil.which("tesseract")
    if path_on_system:
        candidates.append(path_on_system)

    candidates.extend(
        [
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        ]
    )

    for candidate in candidates:
        if candidate and os.path.exists(candidate):
            return candidate

    return None


def preprocess_chat_image(image):
    """Light preprocessing for chat OCR."""
    ImageFilter, ImageOps = _load_pil_modules()
    gray = ImageOps.grayscale(image)
    gray = ImageOps.autocontrast(gray)
    gray = gray.filter(ImageFilter.SHARPEN)
    return gray


def extract_text(image, lang: str = "eng") -> str:
    """Run OCR and normalize the output."""
    pytesseract = _load_pytesseract()
    config = "--oem 3 --psm 6"
    tessdata_dir = os.getenv("TESSDATA_DIR")
    if tessdata_dir:
        normalized_dir = Path(tessdata_dir).resolve().as_posix()
        config = f"{config} --tessdata-dir {normalized_dir}"
        os.environ.setdefault("TESSDATA_PREFIX", normalized_dir)
    raw = pytesseract.image_to_string(image, lang=lang, config=config)
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    return normalize_text("\n".join(lines))
