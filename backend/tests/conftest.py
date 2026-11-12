"""Keep unit tests deterministic: they use the hashing embedder unless a test injects a model."""

from app.config import settings

settings.use_bundled_model = False
