"""Safe source editing shared by the Patcher and the Fixer."""

import ast
import codecs
import io
import tokenize
from collections import Counter
from pathlib import Path

CONTEXT_LINES = 5


def read_source(path: Path) -> tuple[str, bool]:
    """Return the text (newlines untouched) and whether it had a BOM."""
    data = path.read_bytes()
    bom = data.startswith(codecs.BOM_UTF8)
    return data.decode("utf-8-sig"), bom


def write_source(path: Path, text: str, bom: bool) -> None:
    path.write_bytes((codecs.BOM_UTF8 if bom else b"") + text.encode("utf-8"))


def _comments(text: str) -> Counter:
    tokens = tokenize.generate_tokens(io.StringIO(text).readline)
    return Counter(t.string.rstrip() for t in tokens if t.type == tokenize.COMMENT)


def check_edit(before: str, after: str) -> str | None:
    """Return why an edit must be rejected, or None if it is acceptable."""
    try:
        ast.parse(after)
    except SyntaxError as exc:
        return (f"syntax error in the patched code (line {exc.lineno}: {exc.msg}); "
                "the patch was not applied and the original code was kept")
    except ValueError as exc:
        return f"file would not parse: {exc}"
    if _comments(before) - _comments(after):
        return "edit would remove a comment"
    return None


def window(text: str, first_line: int, last_line: int) -> tuple[int, int, str]:
    """Lines around a call site: (start index, end index, text)."""
    lines = text.splitlines(keepends=True)
    start = max(0, first_line - 1 - CONTEXT_LINES)
    end = min(len(lines), last_line + CONTEXT_LINES)
    return start, end, "".join(lines[start:end])
