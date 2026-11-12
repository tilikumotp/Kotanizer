"""Shared parser contract, hashing, metadata and text heuristics."""

from __future__ import annotations

import hashlib
import re
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import Iterable

from loguru import logger

from app.intelligence.text_utils import TURKISH_STOP_WORDS, tr_lower
from app.models.ast_schema import DocumentAST, HeadingNode, SectionNode, SequenceSignal

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".pptx", ".md", ".markdown", ".txt"}
_KINDS = r"ders|hafta|bölüm|modül|konu|ünite|lecture|week|chapter|part|lab"
_SEP = r"[\s_\-.:]"
# "Hafta 3", "Hafta_3", "week-02", "Ders No. 4", "Part II" (roman numerals must be upper-case and separated,
# otherwise Turkish words such as "Konum", "Dersim" or "Dersi" would be read as ordinals 1000, 999, 1).
SEQUENCE_RE = re.compile(
    rf"(?<![^\W_])(?P<kind>(?i:{_KINDS}))(?:{_SEP}*(?i:no)\.?)?"
    rf"(?:{_SEP}*(?P<number>\d{{1,3}})(?!\d)|{_SEP}+(?P<roman>[IVXL]{{1,5}})(?![^\W_]))"
)
# "1. Hafta", "3.Hafta", "03_Ders"
REVERSED_SEQUENCE_RE = re.compile(rf"(?<![^\W_])(?P<number>\d{{1,3}}){_SEP}*(?P<kind>(?i:{_KINDS}))(?![^\W_])")
# "03_Regresyon.pdf", "01 - Giris.md": a bare numeric file-name prefix (3 digits max, so years are not matched)
PREFIX_RE = re.compile(r"^\s*(?P<number>\d{1,3})(?=[\s_\-.)]|$)")
# "VTYS_H01.pdf", "d3 (1).pdf", "W02_Intro.pptx", "L04.pdf": shorthand week/lecture codes in filenames
FILENAME_SHORTHAND_RE = re.compile(
    r"(?:^|(?<=[\s_\-.]))(?P<kind>[hdwlHDWL])[-_.]?(?P<number>\d{1,2})(?=(?:\s*\(\d+\))?(?:[\s_\-.]|$))"
)
_SHORTHAND_KIND = {"h": "hafta", "d": "ders", "w": "week", "l": "lecture"}
_TITLE_PREFIX_RE = re.compile(r"^(?:microsoft\s+(?:word|powerpoint)\s*[-–:]\s*)+", re.IGNORECASE)
_TITLE_EXT_RE = re.compile(r"\.(?:pdf|docx?|pptx?|xlsx?|md|markdown|txt)$", re.IGNORECASE)
_JUNK_TITLE_RE = re.compile(
    r"^(?:"
    r"powerpoint\s+(?:presentation|sunusu)"
    r"|slide\s*\d+|slayt\s*\d+"
    r"|adsız|untitled|document\d*|belge\d*|presentation\d*|sunu\d*"
    r"|sample\s+(?:presentation\s+slides|extended\s+abstract).*"
    r"|article[\s_\-]*\d+.*"
    r"|.*\.indd"
    r")$",
    re.IGNORECASE,
)
_LETTER_RE = re.compile(r"[^\W\d_]", re.UNICODE)
DATE_RE = re.compile(r"\b(?P<year>20\d{2})[-/.](?P<month>0?[1-9]|1[0-2])[-/.](?P<day>0?[1-9]|[12]\d|3[01])\b")
TR_DATE_RE = re.compile(r"\b(?P<day>0?[1-9]|[12]\d|3[01])[-/.](?P<month>0?[1-9]|1[0-2])[-/.](?P<year>20\d{2})\b")
TERM_PATTERNS = (
    re.compile(r"^\s*(?:tanım|definition|theorem|teorem)\s*[:\-]\s*(.{2,100})", re.IGNORECASE),
    re.compile(r"^\s*(.{2,80}?)\s+(?:nedir|is defined as|means)\b", re.IGNORECASE),
)
WORD_RE = re.compile(r"[^\W\d_][\w-]{2,}", re.UNICODE)
REFERENCE_STOP_WORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "are", "was", "were",
    "bir", "ve", "ile", "için", "olan", "olarak", "bu", "şu", "gibi", "daha", "çok",
} | set(TURKISH_STOP_WORDS)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def roman_to_int(value: str) -> int:
    values = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
    total = 0
    previous = 0
    for character in reversed(value.upper()):
        current = values[character]
        total += -current if current < previous else current
        previous = max(previous, current)
    return total


def clean_title(raw: str) -> str:
    candidate = re.sub(r"\s+", " ", raw.replace("\u00a0", " ")).strip(" \t\r\n-–_.:;|")
    if not candidate:
        return ""
    candidate = _TITLE_PREFIX_RE.sub("", candidate).strip()
    if _JUNK_TITLE_RE.match(candidate):
        return ""
    candidate = _TITLE_EXT_RE.sub("", candidate).strip(" \t\r\n-–_.:;|")
    if not candidate or _JUNK_TITLE_RE.match(candidate):
        return ""
    if len(_LETTER_RE.findall(candidate)) < 3:
        return ""
    return candidate


def extract_sequence_signals(path: Path, text: str) -> list[SequenceSignal]:
    signals: list[SequenceSignal] = []
    for source, content in (("filename", path.stem), ("content", text)):
        for regex in (SEQUENCE_RE, REVERSED_SEQUENCE_RE):
            for match in regex.finditer(content):
                groups = match.groupdict()
                number_text = groups.get("number") or groups.get("roman")
                number = int(number_text) if number_text.isdigit() else roman_to_int(number_text)
                signals.append(
                    SequenceSignal(kind=match.group("kind").casefold(), value=match.group(0), number=number, source=source)
                )
        if source == "filename":
            for match in FILENAME_SHORTHAND_RE.finditer(content):
                kind = _SHORTHAND_KIND[match.group("kind").casefold()]
                signals.append(
                    SequenceSignal(
                        kind=kind,
                        value=match.group(0),
                        number=int(match.group("number")),
                        source="filename",
                    )
                )
            prefix = PREFIX_RE.match(content)
            if prefix:
                signals.append(
                    SequenceSignal(kind="prefix", value=prefix.group("number"), number=int(prefix.group("number")), source="filename")
                )
        for regex in (DATE_RE, TR_DATE_RE):
            for match in regex.finditer(content):
                try:
                    date_value = datetime(
                        int(match.group("year")), int(match.group("month")), int(match.group("day"))
                    ).date().isoformat()
                except ValueError:
                    logger.debug("Ignoring invalid date signal in {}", path)
                    continue
                signals.append(SequenceSignal(kind="date", value=match.group(0), date_iso=date_value, source=source))
    unique: dict[tuple[str, str, str], SequenceSignal] = {}
    for signal in signals:
        unique[(signal.kind, signal.value.casefold(), signal.source)] = signal
    return list(unique.values())


def extract_terms(headings: Iterable[str], paragraphs: Iterable[str]) -> tuple[list[str], list[str]]:
    heading_values = list(headings)
    paragraph_values = list(paragraphs)
    defined: set[str] = {value.strip(" :.-") for value in heading_values if value.strip()}
    body = "\n".join(paragraph_values)
    for line in body.splitlines():
        for pattern in TERM_PATTERNS:
            match = pattern.search(line)
            if match:
                defined.add(match.group(1).strip(" :.-"))
    tokens = [tr_lower(word) for word in WORD_RE.findall(body)]
    counts: dict[str, int] = {}
    for token in tokens:
        if token not in REFERENCE_STOP_WORDS:
            counts[token] = counts.get(token, 0) + 1
    for first, second in zip(tokens, tokens[1:]):
        if first not in REFERENCE_STOP_WORDS and second not in REFERENCE_STOP_WORDS:
            phrase = f"{first} {second}"
            counts[phrase] = counts.get(phrase, 0) + 1
    referenced = [word for word, _ in sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:120]]
    return sorted(defined, key=str.casefold), referenced


class BaseParser(ABC):
    """Base class providing stable file metadata and AST construction."""

    @abstractmethod
    def parse(self, path: Path, sha256_hash: str | None = None) -> DocumentAST:
        """Parse one document into the unified AST."""

    def ensure_supported(self, path: Path) -> None:
        if path.suffix.casefold() not in SUPPORTED_EXTENSIONS:
            raise ValueError(f"Unsupported document format: {path.suffix or '(no extension)'}")
        if not path.is_file():
            raise FileNotFoundError(f"Document does not exist: {path}")

    def build_ast(
        self,
        path: Path,
        headings: list[HeadingNode],
        sections: list[SectionNode],
        page_count: int,
        title: str = "",
        sha256_hash: str | None = None,
    ) -> DocumentAST:
        self.ensure_supported(path)
        stat = path.stat()
        plain_text = "\n".join(
            text for section in sections for text in [*section.paragraphs, *section.code_blocks, *section.equations]
        )
        fallback_stem = path.stem.replace("_", " ").replace("-", " ")
        inferred_title = (
            clean_title(title)
            or next((clean_title(heading.text) for heading in headings if heading.level == 1 and clean_title(heading.text)), "")
            or clean_title(fallback_stem)
            or fallback_stem
        )
        defined, referenced = extract_terms((item.text for item in headings), (plain_text,))
        return DocumentAST(
            file_path=str(path.resolve()),
            sha256_hash=sha256_hash or sha256_file(path),
            file_size=stat.st_size,
            extension=path.suffix.casefold(),
            page_count=max(1, page_count),
            title=inferred_title,
            headings=headings,
            sections=sections or [SectionNode()],
            defined_terms=defined,
            referenced_terms=referenced,
            explicit_sequence_signals=extract_sequence_signals(
                path, f"{inferred_title}\n{' '.join(item.text for item in headings)}\n{plain_text[:300]}"
            ),
            modified_at=datetime.fromtimestamp(stat.st_mtime).astimezone().isoformat(),
        )
