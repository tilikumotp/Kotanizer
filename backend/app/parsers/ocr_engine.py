"""Turkish-aware OCR engine selection, page preprocessing and a per-page cache.

The local-first rule from the README applies here too:

* ``rapidocr`` (v3) ships its default CH/EN models inside the wheel, so importing
  it never downloads anything.
* A language routing such as ``tr`` resolves to a PP-OCRv6 multi recognition
  model that is fetched from ModelScope once on first use and cached on disk.
  ``settings.ocr_allow_download = False`` blocks that route entirely (the app
  then falls back to the bundled legacy engine, which cannot read Turkish).
* The packaged desktop build embeds the Turkish model inside the bundle, so the
  tr route runs fully offline there and ``ocr_allow_download`` becomes moot.

The previous ``rapidocr_onnxruntime`` 1.2.x install remains as a fallback
engine: it bundles its own models and works offline, but only supports ch/en.
"""

from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path
from typing import Any, Callable

import numpy as np
from loguru import logger

from app.config import settings

# A scanned page with less ink than this share of dark pixels is not worth a pass.
BLANK_INK_FRACTION = 0.004
_BLANK_PIXEL_MAX = 245
# Turkish route recognition model; the packaged build ships it inside the bundle
# so no download is ever attempted from the (possibly read-only) install dir.
_TURKISH_REC_MODEL = "PP-OCRv6_rec_medium.onnx"
_ocr_engine: Callable[[np.ndarray], list[str]] | None | bool = None
_ocr_lock = threading.Lock()


def _turkish_model_present() -> bool:
    """True when the tr route's model file already ships with the pack (frozen bundle)."""
    try:
        import rapidocr

        return (Path(rapidocr.__file__).parent / "models" / _TURKISH_REC_MODEL).is_file()
    except Exception:
        return False


def _build_v3_params() -> dict[str, Any]:
    """PP-OCRv6 medium rec model: the smallest Turkish-aware route on v3 packs."""
    if settings.ocr_lang.casefold() in ("ch", "en", ""):
        return {}
    from rapidocr import EngineType, ModelType, OCRVersion

    return {
        "Det.engine_type": EngineType.ONNXRUNTIME,
        "Rec.engine_type": EngineType.ONNXRUNTIME,
        "Cls.engine_type": EngineType.ONNXRUNTIME,
        "Rec.lang_type": settings.ocr_lang,
        "Rec.model_type": ModelType.MEDIUM,
        "Rec.ocr_version": OCRVersion.PPOCRV6,
    }


def _load_v3_engine() -> Callable[[np.ndarray], list[str]]:
    from rapidocr import RapidOCR

    engine = RapidOCR(params=_build_v3_params())

    def run(image: np.ndarray) -> list[str]:
        output = engine(image)
        txts = getattr(output, "txts", None) or ()
        return [str(text).strip() for text in txts if text and str(text).strip()]

    return run


def _load_legacy_engine() -> Callable[[np.ndarray], list[str]]:
    from rapidocr_onnxruntime import RapidOCR

    engine = RapidOCR()

    def run(image: np.ndarray) -> list[str]:
        result, _ = engine(image)
        if not result:
            return []
        return [str(item[1]).strip() for item in result if str(item[1]).strip()]

    return run


def _resolve_engine() -> Callable[[np.ndarray], list[str]] | bool:
    """Return a text-line extractor, or ``False`` when no engine is usable."""
    choice = settings.ocr_engine.casefold()
    try:
        params = _build_v3_params()
    except Exception as exc:  # a set ocr_lang cannot be mapped to a route
        logger.warning("RapidOCR v3 {} language route unresolved: {}", settings.ocr_lang, exc)
        params = None
    needs_download = bool(params) and "Rec.lang_type" in params and not _turkish_model_present()
    tr_route = bool(params) and "Rec.lang_type" in params

    if choice != "legacy" and (not needs_download or settings.ocr_allow_download):
        try:
            engine = _load_v3_engine()
            if tr_route and needs_download:
                detail = (
                    f"rec lang={settings.ocr_lang}, PP-OCRv6 medium; first run may fetch"
                    " the model once from ModelScope"
                )
            elif tr_route:
                detail = f"rec lang={settings.ocr_lang}, PP-OCRv6 medium; model embedded in the bundle"
            else:
                detail = "bundled default models"
            logger.info("OCR engine: rapidocr v3 ({})", detail)
            return engine
        except Exception as exc:
            logger.warning("RapidOCR v3 engine unavailable: {}", exc)
            if choice == "rapidocr":
                return False

    if choice == "rapidocr":
        # An explicit v3 request must not silently degrade to the ch/en models.
        logger.warning(
            "RapidOCR v3 requested but KOTANIZER_OCR_ALLOW_DOWNLOAD=0 (or the pack is missing); OCR disabled"
        )
        return False

    try:
        legacy = _load_legacy_engine()
        logger.info(
            "OCR engine: legacy rapidocr_onnxruntime (default ch/en models, no Turkish)"
            if tr_route else
            "OCR engine: legacy rapidocr_onnxruntime"
        )
        return legacy
    except Exception as legacy_exc:
        logger.warning("RapidOCR unavailable: {}", legacy_exc)
        return False


def get_ocr_engine() -> Callable[[np.ndarray], list[str]] | None:
    """Thread-safe lazy engine singleton; None means OCR is not available."""
    global _ocr_engine
    if _ocr_engine is not None:
        return _ocr_engine if _ocr_engine is not False else None
    with _ocr_lock:
        if _ocr_engine is None:
            _ocr_engine = _resolve_engine()
    return _ocr_engine if _ocr_engine is not False else None


def preprocess_image(image: np.ndarray) -> np.ndarray:
    """Grayscale + 1/99 percentile autocontrast; keeps small text legible.

    The result is re-stacked to 3 channels because every RapidOCR pack accepts
    RGB rasters, while grayscale input handling has varied across releases.
    """
    gray = image if image.ndim == 2 else (0.299 * image[..., 0] + 0.587 * image[..., 1] + 0.114 * image[..., 2])
    gray = gray.astype(np.float32)
    low, high = np.percentile(gray, (1.0, 99.0))
    if high - low < 1.0:
        stretched = gray
    else:
        stretched = np.clip((gray - low) * (255.0 / (high - low)), 0, 255)
    flat = stretched.astype(np.uint8)
    return np.stack((flat, flat, flat), axis=-1)


def is_blank_page(image: np.ndarray) -> bool:
    """Ink fraction below the threshold means the page holds nothing to read."""
    gray = image if image.ndim == 2 else preprocess_image(image)
    ink = float(np.count_nonzero(gray < _BLANK_PIXEL_MAX)) / float(gray.size)
    return ink < BLANK_INK_FRACTION


class OcrPageCache:
    """File-per-page JSON cache keyed by page pixels + engine marker.

    OCR is by far the slowest parser step; re-scanning the same PDF (the common
    loop when users rebuild a study book) must not re-run the models. Files land
    under ``<DATA_DIR>/ocr_cache`` so they survive restarts and stay out of the
    SQLite cache versioning.
    """

    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory or settings.data_dir / "ocr_cache"
        self._marker = f"v1:{settings.ocr_lang}:{settings.ocr_engine.casefold()}:{settings.ocr_dpi}"

    def _digest(self, image: np.ndarray) -> str:
        payload = self._marker.encode("utf-8") + np.ascontiguousarray(image).tobytes()
        return hashlib.sha256(payload).hexdigest()

    def get(self, image: np.ndarray) -> list[str] | None:
        path = self.directory / f"{self._digest(image)}.json"
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if payload.get("marker") == self._marker and isinstance(payload.get("lines"), list):
                return [str(line) for line in payload["lines"]]
        except FileNotFoundError:
            return None
        except (OSError, ValueError, AttributeError) as exc:
            logger.debug("Ignoring damaged OCR cache file {}: {}", path.name, exc)
            return None

    def put(self, image: np.ndarray, lines: list[str]) -> None:
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            path = self.directory / f"{self._digest(image)}.json"
            path.write_text(
                json.dumps({"marker": self._marker, "lines": lines}, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError as exc:
            logger.debug("Could not persist OCR page cache: {}", exc)
