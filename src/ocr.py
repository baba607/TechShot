"""Optional PaddleOCR helper for screenshot/PDF price-spec verification.

PaddleOCR is heavy, so it is NOT in requirements.txt.  Install it only when
needed:  pip install -r requirements-ocr.txt
"""

from pathlib import Path


def ocr_image(path, lang="en"):
    """Return recognised text lines from an image/PDF using PaddleOCR."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)
    try:
        from paddleocr import PaddleOCR
    except ImportError as exc:
        raise RuntimeError(
            "PaddleOCR is not installed. Run: pip install -r requirements-ocr.txt"
        ) from exc
    engine = PaddleOCR(use_angle_cls=True, lang=lang, show_log=False)
    result = engine.ocr(str(path), cls=True)
    lines = []
    for page in result or []:
        for row in page or []:
            try:
                lines.append(row[1][0])
            except (IndexError, TypeError):
                continue
    return lines
