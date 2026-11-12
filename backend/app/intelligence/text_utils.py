"""Turkish-aware text normalisation and Zeyrek morphological lemmatization."""

from __future__ import annotations

import logging
import re
import unicodedata
from functools import lru_cache

import numpy as np

WORD_RE = re.compile(r"[^\W\d_]{2,}", re.UNICODE)

TURKISH_STOP_WORDS = frozenset("""
bir ve ile için olan olarak bu şu o gibi daha çok da de ki mi mı mu mü ne her en veya ya ama ancak fakat
ise kadar sonra önce sadece hem ise ayrıca böylece yani çünkü eğer göre üzerinde altında içinde
olur olan oldu olması olduğu olabilir edilir edilen yapılır yapılan yapar verilir bulunur bulunan
the and for with that this from into are was were has have can will not but its their these those
""".split())

_VERB_BLOCK_MORPHEMES = frozenset({
    "Acquire", "Become", "Pass", "Caus", "Aor", "AorPart", "Past", "PastPart",
    "Narr", "NarrPart", "Prog1", "Prog2", "Fut", "FutPart", "Imp", "Opt", "Neces", "Cond",
})
_analyzer = None


def _get_analyzer():
    global _analyzer
    if _analyzer is None:
        logging.getLogger("zeyrek").setLevel(logging.ERROR)
        import zeyrek

        _analyzer = zeyrek.MorphAnalyzer()
    return _analyzer


def tr_casefold(text: str) -> str:
    """Genuine Turkish lowercasing preserving dotless 'ı' for morphological analysis."""
    return text.replace("İ", "i").replace("I", "ı").lower()


def tr_lower(text: str) -> str:
    """Matching key: lower-case and collapse İ/I/ı to 'i'.

    Python's default lower() turns "İ" into "i" + a combining dot, and the Turkish rule I -> ı would
    break English words ("Introduction" vs "introduction"). Collapsing all three keeps both languages
    consistent; the result is only used for matching and ASCII folder names, never shown as text.
    """
    return text.replace("İ", "i").replace("I", "i").replace("ı", "i").lower()


@lru_cache(maxsize=16384)
def nominal_lemma(raw_word: str) -> str | None:
    """Extract clean Turkish nominal/adjectival lemma using Zeyrek, rejecting finite verbs."""
    word = tr_casefold(raw_word)
    if len(word) < 3 or tr_lower(word) in TURKISH_STOP_WORDS:
        return None
    try:
        parses = _get_analyzer()._parse(word)
    except Exception:
        return word if len(word) > 3 else None
    if not parses:
        return word if len(word) > 3 else None

    # 1. Verbal nouns (-ma/-me Inf2 or -iş/-uş Inf3), e.g. "sınıflandırmanın" -> "sınıflandırma", "budama" -> "budama"
    for parse in parses:
        ids = [morpheme.id_ for morpheme, _ in parse.morphemes]
        for inf_id in ("Inf2", "Inf3"):
            if inf_id in ids and "Neg" not in ids:
                idx = ids.index(inf_id)
                root = parse.dict_item.lemma
                if parse.dict_item.primary_pos.value == "Verb" and root.endswith(("mak", "mek")):
                    root = root[:-3]
                parts = [root if i == 0 else surface for i, (_, surface) in enumerate(parse.morphemes[: idx + 1])]
                lemma = tr_casefold("".join(parts))
                return lemma if len(lemma) > 3 else None

    # 2. Exact dictionary match that is a common Noun or Adjective
    for parse in parses:
        if (
            parse.dict_item.primary_pos.value in ("Noun", "Adj")
            and parse.dict_item.secondary_pos.value != "Prop"
            and tr_casefold(parse.dict_item.lemma) == word
        ):
            return word

    # 3. Inflected Noun or Adjective (e.g. "ağaçları" -> "ağaç", "regresyonun" -> "regresyon")
    nominal = [
        parse
        for parse in parses
        if parse.dict_item.primary_pos.value in ("Noun", "Adj")
        and parse.dict_item.secondary_pos.value != "Prop"
        and not any(morpheme.id_ in _VERB_BLOCK_MORPHEMES for morpheme, _ in parse.morphemes)
    ]
    if nominal:
        best = max(nominal, key=lambda parse: len(parse.dict_item.lemma))
        lemma = tr_casefold(best.dict_item.lemma)
        return lemma if len(lemma) >= 3 else None

    # Finite verb / adverb / conjunction: exclude from folder naming
    return None


@lru_cache(maxsize=16384)
def lemmatize_token(raw_word: str) -> str:
    """Return normalized lemma key for vectorizers (falls back to 5-char prefix when unknown)."""
    nom = nominal_lemma(raw_word)
    if nom:
        return tr_lower(nom)
    folded = tr_lower(raw_word)
    try:
        parses = _get_analyzer()._parse(tr_casefold(raw_word))
        if parses:
            lemma = tr_lower(parses[0].dict_item.lemma)
            if lemma.endswith(("mak", "mek")) and len(lemma) > 5:
                lemma = lemma[:-3]
            if len(lemma) >= 3:
                return lemma
    except Exception:
        pass
    return folded[:5]


def tokens(text: str, *, drop_stop_words: bool = True) -> list[str]:
    result = [tr_lower(match) for match in WORD_RE.findall(text)]
    if drop_stop_words:
        result = [token for token in result if token not in TURKISH_STOP_WORDS]
    return result


def stem(token: str, length: int = 5) -> str:
    """5-character stem for fast vectorization."""
    return token[:length]


def stemmed_tokens(text: str) -> list[str]:
    return [token[:5] for token in tokens(text) if len(token) > 2]


def stem_analyzer(text: str) -> list[str]:
    """Analyzer for scikit-learn vectorizers: lemmatized unigrams plus bigrams."""
    words = stemmed_tokens(text)
    return words + [f"{first} {second}" for first, second in zip(words, words[1:])]


def ascii_fold(value: str) -> str:
    """ASCII-fold including the dotless ı that NFKD alone silently drops."""
    value = value.replace("ı", "i").replace("İ", "I")
    return unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")


def natural_key(value: str) -> list[object]:
    parts = re.split(r"(\d+)", tr_lower(value))
    return [int(part) if part.isdigit() else part for part in parts]


def center_normalize(embeddings: np.ndarray) -> np.ndarray:
    """Subtract the corpus mean, then L2-normalise.

    Embedding models (and hashed bag-of-words vectors) put every document in a narrow cone,
    so raw cosine thresholds are model-specific. Centering makes distances relative to the
    corpus being analysed and therefore comparable across backends.
    """
    if len(embeddings) == 0:
        return embeddings
    centered = embeddings - embeddings.mean(axis=0, keepdims=True)
    norms = np.linalg.norm(centered, axis=1, keepdims=True)
    return np.divide(centered, norms, out=np.zeros_like(centered), where=norms > 1e-9)
