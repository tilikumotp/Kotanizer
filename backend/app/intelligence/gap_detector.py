"""Semantic duplicate/version detection and curriculum gap inference."""

from __future__ import annotations

import re
from itertools import combinations
from pathlib import Path

import numpy as np

from app.intelligence.ordinals import primary_ordinal, same_ordinal_scheme
from app.intelligence.text_utils import tokens
from app.models.api_schema import DuplicatePair, GapWarning
from app.models.ast_schema import DocumentAST

NEAR_DUPLICATE_SHINGLE_JACCARD = 0.80  # 3-word shingles: only true copies/versions get this high
EMBEDDING_DUPLICATE_COSINE = 0.94      # embedding similarity alone is not enough ...
EMBEDDING_DUPLICATE_WORD_JACCARD = 0.60  # ... it must be backed by real vocabulary overlap
JUMP_RATIO = 1.6      # consecutive distance must be this many times the cluster's typical step ...
JUMP_MIN_EXCESS = 0.30  # ... and exceed it by at least this much (centered-cosine units)
MAX_LISTED_MISSING = 5
_COPY_STEM_RE = re.compile(r"(?:[\s_\-.]*(?:kopya\w*|copy|yedek|dup\w*)|\(\d+\))\s*$", re.IGNORECASE)


def _normalize_rows(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return np.divide(matrix, norms, out=np.zeros_like(matrix, dtype=float), where=norms > 1e-12)


def _jaccard(first: set, second: set) -> float:
    union = first | second
    return len(first & second) / len(union) if union else 0.0


class GapDetector:
    def detect_duplicates(
        self, documents: list[DocumentAST], embeddings: np.ndarray
    ) -> list[DuplicatePair]:
        if len(documents) != len(embeddings):
            raise ValueError("Document and embedding counts must match")
        if len(documents) < 2:
            return []
        normalized = _normalize_rows(np.asarray(embeddings, dtype=float))
        similarity = normalized @ normalized.T  # one matrix product instead of n^2 sklearn calls
        words = [self._paragraph_terms(document) for document in documents]
        shingles = [self._shingles(document) for document in documents]
        results: list[DuplicatePair] = []
        for first, second in combinations(range(len(documents)), 2):
            exact = documents[first].sha256_hash == documents[second].sha256_hash
            cosine = float(similarity[first, second])
            s1, s2 = shingles[first], shingles[second]
            max_shingles = max(len(s1), len(s2))
            shingle_overlap = (
                _jaccard(s1, s2)
                if max_shingles > 0 and min(len(s1), len(s2)) >= NEAR_DUPLICATE_SHINGLE_JACCARD * max_shingles
                else 0.0
            )
            if not (
                exact
                or shingle_overlap >= NEAR_DUPLICATE_SHINGLE_JACCARD
                or (cosine >= EMBEDDING_DUPLICATE_COSINE and _jaccard(words[first], words[second]) >= EMBEDDING_DUPLICATE_WORD_JACCARD)
            ):
                continue
            primary = self._choose_primary(documents[first], documents[second])
            redundant = documents[second] if primary == documents[first].file_path else documents[first]
            results.append(
                DuplicatePair(
                    first_path=documents[first].file_path,
                    second_path=documents[second].file_path,
                    similarity=1.0 if exact else max(cosine, shingle_overlap),
                    recommended_primary=primary,
                    archive_path=str(Path(redundant.file_path).parent / "_Arsiv_Kopyalar" / Path(redundant.file_path).name),
                )
            )
        return results

    def detect_gaps(
        self,
        ordered_documents: list[DocumentAST],
        embeddings_by_path: dict[str, np.ndarray],
        cluster_distances: np.ndarray | None = None,  # kept for API compatibility; no longer used
    ) -> list[GapWarning]:
        warnings: list[GapWarning] = []
        if len(ordered_documents) < 2:
            return warnings
        steps = self._consecutive_distances(ordered_documents, embeddings_by_path)
        known_tokens: set[str] = set()
        seen_terms: set[str] = set()
        self._learn(ordered_documents[0], known_tokens, seen_terms)
        for index in range(1, len(ordered_documents)):
            previous, current = ordered_documents[index - 1], ordered_documents[index]
            warnings.extend(self._ordinal_warnings(previous, current))
            step = steps[index - 1]
            reference = self._typical_step(steps, index - 1)
            if step is not None and reference is not None and step > max(JUMP_RATIO * reference, reference + JUMP_MIN_EXCESS):
                own = {token for term in current.defined_terms for token in tokens(term)}
                # vocabulary the document leans on that nothing before it introduced
                unresolved = [
                    term for term in current.referenced_terms
                    if term not in seen_terms and not ({*term.split()} & (known_tokens | own))
                ]
                if unresolved:
                    prev_name = Path(previous.file_path).name
                    curr_name = Path(current.file_path).name
                    warnings.append(
                        GapWarning(
                            kind="unexplained_prerequisite",
                            before_path=previous.file_path,
                            after_path=current.file_path,
                            inferred_topic=", ".join(unresolved[:5]),
                            details=(
                                f"{prev_name} → {curr_name} arasında anlamsal sıçrama ({step:.2f}; "
                                f"küme ortalaması {reference:.2f}, {step / max(reference, 1e-9):.1f} kat)."
                            ),
                        )
                    )
            self._learn(current, known_tokens, seen_terms)  # fixed: the first document's definitions were lost
        return warnings

    @staticmethod
    def _learn(document: DocumentAST, known_tokens: set[str], seen_terms: set[str]) -> None:
        known_tokens.update(token for term in document.defined_terms for token in tokens(term))
        seen_terms.update(document.referenced_terms)

    @staticmethod
    def _consecutive_distances(
        ordered: list[DocumentAST], embeddings_by_path: dict[str, np.ndarray]
    ) -> list[float | None]:
        steps: list[float | None] = []
        for previous, current in zip(ordered, ordered[1:]):
            first, second = embeddings_by_path.get(previous.file_path), embeddings_by_path.get(current.file_path)
            if first is None or second is None:
                steps.append(None)
                continue
            denominator = float(np.linalg.norm(first) * np.linalg.norm(second))
            steps.append(1.0 - float(np.dot(first, second)) / denominator if denominator > 1e-12 else None)
        return steps

    @staticmethod
    def _typical_step(steps: list[float | None], index: int) -> float | None:
        """Median of the other consecutive distances (leave-one-out), so a gap cannot hide itself."""
        others = [value for position, value in enumerate(steps) if position != index and value is not None]
        return float(np.median(others)) if others else None

    @staticmethod
    def _ordinal_warnings(previous: DocumentAST, current: DocumentAST) -> list[GapWarning]:
        first, second = primary_ordinal(previous), primary_ordinal(current)
        if first is None or second is None or not same_ordinal_scheme(first[0], second[0]) or second[1] - first[1] <= 1:
            return []  # different numbering schemes (e.g. "ders" vs "lab") are never compared
        missing = list(range(first[1] + 1, second[1]))
        prev_name = Path(previous.file_path).name
        curr_name = Path(current.file_path).name
        details = f"{prev_name} ({first[1]}) ile {curr_name} ({second[1]}) arasında sıra atlaması var."
        if len(missing) > MAX_LISTED_MISSING:
            return [GapWarning(
                kind="explicit_ordinal", before_path=previous.file_path, after_path=current.file_path,
                missing_number=missing[0], details=f"{details} Toplam {len(missing)} ara numara eksik.",
            )]
        return [
            GapWarning(
                kind="explicit_ordinal", before_path=previous.file_path, after_path=current.file_path,
                missing_number=number, details=details,
            )
            for number in missing
        ]

    @staticmethod
    def _paragraph_terms(document: DocumentAST) -> set[str]:
        return set(tokens(document.full_text, drop_stop_words=False))

    @staticmethod
    def _shingles(document: DocumentAST, size: int = 3, limit: int = 20000) -> set[tuple[str, ...]]:
        words = tokens(document.full_text, drop_stop_words=False)[:limit]
        return {tuple(words[index:index + size]) for index in range(max(0, len(words) - size + 1))}

    @staticmethod
    def _choose_primary(first: DocumentAST, second: DocumentAST) -> str:
        first_length = len(first.full_text)
        second_length = len(second.full_text)
        if first_length != second_length:
            return first.file_path if first_length > second_length else second.file_path
        first_copy = bool(_COPY_STEM_RE.search(Path(first.file_path).stem))
        second_copy = bool(_COPY_STEM_RE.search(Path(second.file_path).stem))
        if first_copy != second_copy:
            return second.file_path if first_copy else first.file_path
        first_name_len = len(Path(first.file_path).name)
        second_name_len = len(Path(second.file_path).name)
        if first_name_len != second_name_len:
            return first.file_path if first_name_len < second_name_len else second.file_path
        first_modified = first.modified_at or ""
        second_modified = second.modified_at or ""
        return first.file_path if first_modified >= second_modified else second.file_path
