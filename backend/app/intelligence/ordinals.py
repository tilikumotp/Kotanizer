"""Pick one reliable (kind, number) ordinal and date per document."""

from __future__ import annotations

from app.models.ast_schema import DocumentAST

# filename signals beat content signals; a named kind ("hafta 3") beats a bare numeric prefix ("03_...")
_KIND_RANK = {"prefix": 1}
_COURSE_UNIT_KINDS = frozenset({"ders", "hafta", "lecture", "week", "prefix"})


def primary_ordinal(document: DocumentAST) -> tuple[str, int] | None:
    candidates = [
        (index, signal)
        for index, signal in enumerate(document.explicit_sequence_signals)
        if signal.number is not None
    ]
    if not candidates:
        return None
    _, best = min(
        candidates,
        key=lambda item: (item[1].source != "filename", _KIND_RANK.get(item[1].kind, 0), item[0]),
    )
    return best.kind, int(best.number)  # type: ignore[arg-type]


def same_ordinal_scheme(first_kind: str, second_kind: str) -> bool:
    """Course week/lesson units are comparable across files; distinct schemes like 'lab' stay separate."""
    if first_kind == second_kind:
        return True
    return first_kind in _COURSE_UNIT_KINDS and second_kind in _COURSE_UNIT_KINDS


def primary_date(document: DocumentAST) -> str | None:
    dates = sorted(
        (signal for signal in document.explicit_sequence_signals if signal.date_iso),
        key=lambda signal: (signal.source != "filename", signal.date_iso),
    )
    return dates[0].date_iso if dates else None
