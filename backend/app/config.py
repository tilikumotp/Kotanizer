"""Application configuration and local data paths."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_data_dir() -> Path:
    return Path(os.getenv("LOCALAPPDATA", Path.home())) / "Kotanizer"


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(env_prefix="KOTANIZER_", env_file=".env", extra="ignore")

    app_name: str = "Kotanizer"
    host: str = "127.0.0.1"
    port: int = Field(default=8765, ge=1, le=65535)
    data_dir: Path = _default_data_dir()
    database_path: Path | None = None
    model_id: str = "intfloat/multilingual-e5-small"
    onnx_model_path: Path | None = None
    model2vec_model_path: Path | None = None
    model2vec_model_id: str | None = None
    model_cache_dir: Path | None = None
    ollama_base_url: str | None = None
    ollama_model: str = "qwen2.5:3b"
    enable_llm_tiebreaker: bool = False
    use_bundled_model: bool = True
    max_upload_bytes: int = 100 * 1024 * 1024
    ocr_max_pages: int = Field(default=15, ge=0, description="Scanned-PDF OCR page limit; 0 disables OCR")
    ocr_dpi: int = Field(default=150, ge=72, le=600)
    ocr_lang: str = Field(default="tr", description="RapidOCR recognition language code (tr for Turkish)")
    ocr_preprocess: bool = Field(default=True, description="Grayscale + autocontrast before OCR rasters")
    ocr_blank_skip: bool = Field(default=True, description="Skip OCR on near-empty pages (ink fraction check)")
    ocr_engine: str = Field(
        default="auto",
        description="OCR engine: auto | rapidocr (v3, PP-OCRv5/v6 routes) | legacy (rapidocr-onnxruntime)",
    )
    ocr_allow_download: bool = Field(
        default=True,
        description="Allow the v3 RapidOCR pack to fetch Turkish model files on first use (one-time, cached locally)",
    )
    figures_min_side: int = Field(default=96, ge=16, description="Figures smaller than this (min side px) are dropped")
    figures_max_per_doc: int = Field(default=100, ge=1, description="Maximum figures kept per document")
    figures_repeat_ratio: float = Field(
        default=0.4, ge=0.05, le=1.0, description="Digests appearing on more than this share of pages are dropped"
    )

    @property
    def db_path(self) -> Path:
        if self.database_path:
            return self.database_path
        return self.data_dir / "kotanizer.sqlite3"

    @property
    def model_cache(self) -> Path:
        return self.model_cache_dir or self.data_dir / "models"

    @property
    def bundled_model2vec(self) -> Path | None:
        """Model2Vec model shipped inside the installer (or the source tree during development)."""
        if not self.use_bundled_model:
            return None
        candidates: list[Path] = []
        if getattr(sys, "frozen", False):
            if hasattr(sys, "_MEIPASS"):
                candidates.append(Path(sys._MEIPASS) / "models" / "model2vec")
            candidates.append(Path(sys.executable).parent / "models" / "model2vec")
        candidates.append(Path(__file__).parents[1] / "models" / "model2vec")
        return next((item for item in candidates if (item / "model.safetensors").is_file()), None)


settings = Settings()
