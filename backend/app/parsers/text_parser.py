"""Markdown and plain-text parser with tables, code and math preservation."""

from __future__ import annotations

import re
from pathlib import Path

from loguru import logger

from app.models.ast_schema import DocumentAST, HeadingNode, SectionNode
from app.parsers.base_parser import BaseParser

HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
TABLE_RE = re.compile(r"^\s*\|.*\|\s*$")
MATH_RE = re.compile(r"^\s*\$\$(.+?)\$\$\s*$")
INLINE_MATH_RE = re.compile(r"(?<!\$)\$(?!\$)(.+?)(?<!\$)\$(?!\$)")


class TextParser(BaseParser):
    @staticmethod
    def _read_text(path: Path) -> str:
        """Decode with UTF-8 first, then charset detection, then common Windows code pages.

        Turkish ANSI (CP1254) txt files must parse instead of being skipped silently.
        """
        try:
            raw = path.read_bytes()
        except OSError as exc:
            logger.warning("Unable to read text document {}: {}", path, exc)
            raise ValueError(f"Text document is not readable: {path.name}") from exc
        try:
            return raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            pass
        # BOM'lu UTF-16 dosyaları (ör. Windows'tan kaydedilmiş log çıktıları).
        # BOM varsa UTF-16 decoding zorunlu: bozuk/kırpık UTF-16, yanlış bir kod sayfasıyla
        # sessizce "çözülmüş" çöp metin olarak geçmesin, hata olarak raporlansın.
        if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
            try:
                return raw.decode("utf-16")
            except UnicodeDecodeError as exc:
                raise ValueError(f"Text document looks like corrupt UTF-16: {path.name}") from exc
        try:
            from charset_normalizer import from_bytes

            match = from_bytes(raw).best()
            if match is not None:
                decoded = str(match)
                logger.info("Detected {} encoding for {}: {}", match.encoding, path.name, path)
                return decoded
        except Exception as exc:  # noqa: BLE001 - any schema/version drift degrades to hardcoded chain
            logger.debug("charset-normalizer unavailable/failed ({}); using hardcoded code-page fallback", exc)
        for encoding in ("cp1254", "cp1252", "cp1250", "latin-1"):
            try:
                decoded = raw.decode(encoding)
            except UnicodeDecodeError:
                continue
            logger.info("Text document {} decoded with hardened fallback encoding {}", path.name, encoding)
            return decoded
        logger.warning("Unable to decode text document {}: no supported encoding matched", path)
        raise ValueError(f"Text document is not readable UTF-8: {path.name}")

    def parse(self, path: Path, sha256_hash: str | None = None) -> DocumentAST:
        self.ensure_supported(path)
        text = self._read_text(path)
        sections = [SectionNode()]
        headings: list[HeadingNode] = []
        lines = text.splitlines()
        index = 0
        in_code = False
        in_math = False
        code_lines: list[str] = []
        math_lines: list[str] = []
        paragraph_lines: list[str] = []

        def flush_paragraph() -> None:
            if paragraph_lines:
                sections[-1].paragraphs.append(" ".join(line.strip() for line in paragraph_lines))
                paragraph_lines.clear()

        while index < len(lines):
            line = lines[index]
            if line.strip().startswith("```") or line.strip().startswith("~~~"):
                flush_paragraph()
                if in_code:
                    sections[-1].code_blocks.append("\n".join(code_lines))
                    code_lines.clear()
                in_code = not in_code
                index += 1
                continue
            if in_code:
                code_lines.append(line)
                index += 1
                continue
            if in_math:
                if line.strip().startswith("$$"):
                    sections[-1].equations.append("\n".join(math_lines).strip())
                    math_lines.clear()
                    in_math = False
                else:
                    math_lines.append(line)
                index += 1
                continue
            heading_match = HEADING_RE.match(line)
            if heading_match:
                flush_paragraph()
                heading_text = heading_match.group(2).strip()
                level = len(heading_match.group(1))
                headings.append(HeadingNode(level=level, text=heading_text, page=1))
                sections.append(SectionNode(heading=heading_text))
                index += 1
                continue
            if TABLE_RE.match(line):
                flush_paragraph()
                rows: list[list[str]] = []
                while index < len(lines) and TABLE_RE.match(lines[index]):
                    cells = [cell.strip() for cell in lines[index].strip().strip("|").split("|")]
                    if not all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
                        rows.append(cells)
                    index += 1
                if rows:
                    sections[-1].tables.append(rows)
                continue
            math_match = MATH_RE.match(line)
            if math_match:
                flush_paragraph()
                sections[-1].equations.append(math_match.group(1).strip())
            elif line.strip() == "$$":
                flush_paragraph()
                in_math = True
            elif not line.strip():
                flush_paragraph()
            elif re.match(r"^\s*(?:[-*+]|\d+[.)])\s+", line):
                flush_paragraph()
                sections[-1].paragraphs.append(line.strip())
            else:
                sections[-1].equations.extend(match.group(1).strip() for match in INLINE_MATH_RE.finditer(line))
                paragraph_lines.append(line)
            index += 1
        flush_paragraph()
        if in_code:
            sections[-1].code_blocks.append("\n".join(code_lines))
        if in_math:
            sections[-1].equations.append("\n".join(math_lines).strip())
        title = next((item.text for item in headings if item.level == 1), "")
        return self.build_ast(path, headings, sections, 1, title, sha256_hash)
