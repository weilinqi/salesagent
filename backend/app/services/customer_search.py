"""Search visible customer values before slicing a page."""
import re
import unicodedata
from collections import Counter
from typing import Literal

MatchMode = Literal["contains", "exact", "empty", "nonempty", "duplicate"]


def _fold(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value or "").casefold().split())


def _value(value: str, column: dict) -> str:
    text = _fold(value)
    if column.get("semantic_type") == "phone":
        return re.sub(r"[()\s-]", "", text)
    return text


def duplicate_counts(rows, column: dict) -> Counter:
    counts = Counter(_value((row.cells or {}).get(column["key"]), column) for row in rows)
    return Counter({value: n for value, n in counts.items() if value and n > 1})


def filter_rows(rows, columns, search, column_key, mode: MatchMode, pending_items):
    selected = [columns[column_key]] if column_key else list(columns.values())
    query = _fold(search)
    if mode == "duplicate":
        column = columns[column_key]
        counts = duplicate_counts(rows, column)
        groups = {value: [] for value in counts}
        for row in rows:
            value = _value((row.cells or {}).get(column_key), column)
            if value in groups:
                groups[value].append(row)
        # Keep the first occurrence order and every original row number.
        return [row for group in groups.values() for row in group]
    if mode in ("empty", "nonempty"):
        return [row for row in rows if bool(_fold((row.cells or {}).get(column_key))) == (mode == "nonempty")]
    if not query:
        return rows

    terms = [query] if mode == "exact" else query.split()
    # Precompute the phone variants so ordinary fields keep punctuation.
    needles = [(term, _value(term, {"semantic_type": "phone"})) for term in terms]

    def matches(row):
        cells = row.cells or {}
        values = [(_value(cells.get(col["key"]), col), col.get("semantic_type") == "phone")
                  for col in selected]
        if not column_key:
            values.extend((_fold(item.get(key)), False) for item in pending_items(row)
                          for key in ("label", "value"))
        for term, phone in needles:
            for value, is_phone in values:
                needle = phone if is_phone else term
                if needle and (needle == value if mode == "exact" else needle in value):
                    break
            else:
                return False
        return True

    return [row for row in rows if matches(row)]
