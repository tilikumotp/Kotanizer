"""Local ONNX, Model2Vec static embeddings and Zeyrek-lemmatized CPU fallback."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
from loguru import logger
from sklearn.feature_extraction.text import HashingVectorizer
from sklearn.preprocessing import normalize

from app.config import settings
from app.database.repository import Repository
from app.intelligence.text_utils import stem_analyzer
from app.models.ast_schema import DocumentAST
from app.parsers.base_parser import clean_title


class Embedder:
    """Builds title/heading, introduction and body pooled document vectors."""

    _fallback_notice_logged = False
    _m2v_cache: dict[str, object] = {}

    def __init__(self, repository: Repository | None = None, model2vec_model: object | None = None) -> None:
        self.repository = repository
        self._session = None
        self._tokenizer = None
        self._m2v = None
        self._hybrid_hash = False
        self.provider = "local-hashing-cpu"
        self.cache_signature = "hashing-v6:384:fast-stem"
        # Stateless (so per-document caching stays valid) and powered by Zeyrek Turkish lemmatization.
        self._fallback = HashingVectorizer(
            n_features=384, alternate_sign=False, norm=None, analyzer=stem_analyzer
        )
        model_path = settings.onnx_model_path
        if model_path is None:
            candidate = settings.model_cache / "model.onnx"
            model_path = candidate if candidate.exists() else None
        m2v_path = settings.model2vec_model_path
        if m2v_path is None:
            m2v_candidate = settings.model_cache / "model2vec"
            m2v_path = m2v_candidate if m2v_candidate.exists() else settings.bundled_model2vec

        if model2vec_model is not None:
            self._m2v = model2vec_model
            self.provider = "model2vec-cpu"
            self.cache_signature = f"model2vec-custom|{type(model2vec_model).__name__}|views4"
        elif model_path is not None and model_path.exists():
            self._load_onnx(model_path)
        elif m2v_path is not None or settings.model2vec_model_id:
            self._load_model2vec(str(m2v_path or settings.model2vec_model_id))
        elif not type(self)._fallback_notice_logged:
            logger.info(
                "No local ONNX or Model2Vec model at {}; using Zeyrek-lemmatized deterministic embeddings.",
                settings.model_cache,
            )
            type(self)._fallback_notice_logged = True

    def _load_model2vec(self, model_ref: str) -> None:
        try:
            cached_model = type(self)._m2v_cache.get(model_ref)
            if cached_model is None:
                from model2vec import StaticModel

                cached_model = StaticModel.from_pretrained(model_ref, force_download=False)
                type(self)._m2v_cache[model_ref] = cached_model
                logger.info("Loaded Model2Vec static embedding model from {}", model_ref)
            self._m2v = cached_model
            self._hybrid_hash = True
            self.provider = "model2vec-cpu"
            self.cache_signature = f"model2vec|{model_ref}|views6-hybrid"
        except Exception as exc:
            logger.warning("Unable to load Model2Vec model ({}); falling back to Zeyrek hashing: {}", model_ref, exc)
            self._m2v = None

    def _load_onnx(self, model_path: Path) -> None:
        try:
            import onnxruntime as ort
            from transformers import AutoTokenizer
        except ImportError as exc:
            raise RuntimeError("ONNX embedding requires onnxruntime-directml and transformers") from exc
        tokenizer = AutoTokenizer.from_pretrained(
            settings.model_id, cache_dir=settings.model_cache, local_files_only=True
        )
        available = ort.get_available_providers()
        providers = ["DmlExecutionProvider", "CPUExecutionProvider"] if "DmlExecutionProvider" in available else ["CPUExecutionProvider"]
        try:
            session = ort.InferenceSession(str(model_path), providers=providers)
        except Exception as exc:
            if providers == ["CPUExecutionProvider"]:
                raise RuntimeError(f"Unable to initialize the local ONNX model: {exc}") from exc
            logger.warning("DirectML could not initialize the ONNX model; retrying on CPU: {}", exc)
            session = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
        self.provider = session.get_providers()[0]
        self._session = session
        self._tokenizer = tokenizer
        stat = model_path.stat()
        self.cache_signature = (
            f"{settings.model_id}|{model_path.resolve()}|{stat.st_size}|{stat.st_mtime_ns}|{self.provider}|views6"
        )
        logger.info("Loaded ONNX embedding model with {}", self.provider)

    @staticmethod
    def _views(document: DocumentAST, prefix: str = "") -> tuple[str, str, str]:
        stem_hint = clean_title(Path(document.file_path).stem.replace("_", " ").replace("-", " "))
        title_view = prefix + f"{stem_hint} {document.title[:120]}"
        structure = prefix + " ".join(
            [
                *(heading.text for heading in document.headings),
                *document.defined_terms,
                *(paragraph for section in document.sections[:2] for paragraph in section.paragraphs[:3]),
            ]
        )
        # Key terms come first: the ONNX tokenizer truncates at 512 tokens, so terms placed last were
        # silently dropped for every document longer than about 400 words.
        body = prefix + " ".join(
            [*document.referenced_terms[:40],
             *(paragraph for section in document.sections for paragraph in section.paragraphs)]
        )
        return title_view, structure, body

    @staticmethod
    def _sublinear(vectors: np.ndarray) -> np.ndarray:
        return np.log1p(vectors)

    def _onnx_supports_dynamic_batch(self) -> bool:
        if self._session is None:
            return False
        inputs = self._session.get_inputs()
        return bool(inputs) and all(
            getattr(item, "shape", None)
            and (item.shape[0] is None or not isinstance(item.shape[0], (int, np.integer)))
            for item in inputs
        )

    def _onnx_encode_batch(self, texts: list[str]) -> np.ndarray:
        encoded = self._tokenizer(
            texts, return_tensors="np", truncation=True, max_length=512, padding="longest"
        )
        inputs = {item.name for item in self._session.get_inputs()}
        feed = {name: value.astype(np.int64) for name, value in encoded.items() if name in inputs}
        outputs = self._session.run(None, feed)
        output_names = [item.name for item in self._session.get_outputs()]
        if not outputs:
            raise RuntimeError("The ONNX model returned no embedding output")
        output = outputs[output_names.index("sentence_embedding")] if "sentence_embedding" in output_names else outputs[0]
        vectors = np.asarray(output, dtype=np.float32)
        if vectors.ndim == 3:
            mask = encoded.get("attention_mask", np.ones(vectors.shape[:2], dtype=np.int64)).astype(np.float32)[..., None]
            vectors = (vectors * mask).sum(axis=1) / np.maximum(mask.sum(axis=1), 1.0)
        if vectors.ndim != 2 or vectors.shape[0] != len(texts):
            raise RuntimeError("The ONNX model returned embeddings with an unexpected batch shape")
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        return vectors / np.maximum(norms, 1e-12)

    def _onnx_encode(self, text: str) -> np.ndarray:
        encoded = self._tokenizer(
            text, return_tensors="np", truncation=True, max_length=512, padding="longest"
        )
        inputs = {item.name for item in self._session.get_inputs()}
        feed = {name: value.astype(np.int64) for name, value in encoded.items() if name in inputs}
        outputs = self._session.run(None, feed)
        output_names = [item.name for item in self._session.get_outputs()]
        if not outputs:
            raise RuntimeError("The ONNX model returned no embedding output")
        output = outputs[output_names.index("sentence_embedding")] if "sentence_embedding" in output_names else outputs[0]
        vector = np.asarray(output, dtype=np.float32)
        if vector.ndim == 3:
            mask = encoded.get("attention_mask", np.ones(vector.shape[:2], dtype=np.int64)).astype(np.float32)[..., None]
            vector = (vector * mask).sum(axis=1) / np.maximum(mask.sum(axis=1), 1.0)
        vector = vector.reshape(-1)
        norm = np.linalg.norm(vector)
        return vector / norm if norm else vector

    def embed_documents(self, documents: list[DocumentAST]) -> np.ndarray:
        if not documents:
            return np.empty((0, 384), dtype=np.float32)
        cached: dict[str, np.ndarray] = {}
        missing: list[DocumentAST] = []
        if self.repository is not None:
            for document in documents:
                record = self.repository.get_cached_document(document.sha256_hash)
                if record and record["embedding"]:
                    try:
                        archive = np.load(io.BytesIO(record["embedding"]), allow_pickle=False)
                        if isinstance(archive, np.lib.npyio.NpzFile):
                            try:
                                if (
                                    "vector" in archive.files
                                    and "signature" in archive.files
                                    and str(archive["signature"].item()) == self.cache_signature
                                ):
                                    vector = archive["vector"]
                                    if vector.ndim == 1:
                                        cached[document.sha256_hash] = vector.astype(np.float32)
                                        continue
                            finally:
                                archive.close()
                    except (OSError, ValueError) as exc:
                        logger.warning("Ignoring invalid cached embedding for {}: {}", document.file_path, exc)
                missing.append(document)
        else:
            missing = documents[:]
        if missing and self._session is not None and self._onnx_supports_dynamic_batch():
            all_views = [self._views(document, "passage: ") for document in missing]
            flat = [text for views in all_views for text in views]
            encoded_batches = [
                self._onnx_encode_batch(flat[start:start + 32])
                for start in range(0, len(flat), 32)
            ]
            vectors = np.vstack(encoded_batches)
            for index, document in enumerate(missing):
                start = index * 3
                vector = 0.45 * vectors[start] + 0.35 * vectors[start + 1] + 0.20 * vectors[start + 2]
                vector /= max(float(np.linalg.norm(vector)), 1e-12)
                cached[document.sha256_hash] = vector.astype(np.float32)
        elif missing and self._session is not None:
            for document in missing:
                structure, intro, body = self._views(document, "passage: ")
                vector = (
                    0.45 * self._onnx_encode(structure)
                    + 0.35 * self._onnx_encode(intro)
                    + 0.20 * self._onnx_encode(body)
                )
                vector /= max(float(np.linalg.norm(vector)), 1e-12)
                cached[document.sha256_hash] = vector.astype(np.float32)
        elif missing and self._m2v is not None:
            all_views = [self._views(document) for document in missing]
            flat = [text for views in all_views for text in views]
            vectors = np.asarray(self._m2v.encode(flat), dtype=np.float32)
            vectors /= np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)
            hash_vectors = None
            if self._hybrid_hash:
                hash_vectors = self._sublinear(self._fallback.transform(flat).toarray().astype(np.float32))
                hash_vectors /= np.maximum(np.linalg.norm(hash_vectors, axis=1, keepdims=True), 1e-12)
            for index, document in enumerate(missing):
                start = index * 3
                m2v_vec = 0.45 * vectors[start] + 0.35 * vectors[start + 1] + 0.20 * vectors[start + 2]
                m2v_vec /= max(float(np.linalg.norm(m2v_vec)), 1e-12)
                if hash_vectors is not None:
                    h_vec = 0.45 * hash_vectors[start] + 0.35 * hash_vectors[start + 1] + 0.20 * hash_vectors[start + 2]
                    h_vec /= max(float(np.linalg.norm(h_vec)), 1e-12)
                    vector = np.concatenate([0.55 * m2v_vec, 0.85 * h_vec])
                else:
                    vector = m2v_vec
                vector /= max(float(np.linalg.norm(vector)), 1e-12)
                cached[document.sha256_hash] = vector.astype(np.float32)
        elif missing:
            all_views = [self._views(document) for document in missing]
            flat = [text for views in all_views for text in views]
            vectors = self._sublinear(self._fallback.transform(flat).toarray().astype(np.float32))
            vectors /= np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)
            for index, document in enumerate(missing):
                start = index * 3
                vector = 0.45 * vectors[start] + 0.35 * vectors[start + 1] + 0.20 * vectors[start + 2]
                vector /= max(float(np.linalg.norm(vector)), 1e-12)
                cached[document.sha256_hash] = vector.astype(np.float32)
        if missing and self.repository is not None:
            for document in missing:
                buffer = io.BytesIO()
                np.savez_compressed(
                    buffer,
                    vector=cached[document.sha256_hash],
                    signature=np.asarray(self.cache_signature),
                )
                import json

                self.repository.save_cached_document(
                    document.sha256_hash, document.file_path, json.dumps(document.model_dump(), ensure_ascii=False),
                    buffer.getvalue(),
                )
        return normalize(np.vstack([cached[item.sha256_hash] for item in documents])).astype(np.float32)
