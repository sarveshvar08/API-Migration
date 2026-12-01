"""Unit tests for agents/patcher.py. The LLM is replaced by a stub."""

import textwrap
from pathlib import Path

import pytest

from agents import patcher
from agents.scanner import scan_source


def patch_source(tmp_path: Path, code: str, rules, llm_answers: dict[str, str] | None = None,
                 monkeypatch=None, newline: str = "\n"):
    """Write `code` to a file, scan and patch it, return (new text, patches)."""
    code = textwrap.dedent(code).replace("\n", newline)
    path = tmp_path / "m.py"
    path.write_bytes(code.encode("utf-8"))
    sites = scan_source(code, "m.py", rules, "pandas")
    if monkeypatch is not None:
        def fake(text, site, rule):
            return patcher.Replacement(replacement=llm_answers[site.snippet], explanation="stub")
        monkeypatch.setattr(patcher, "_llm_replacement", fake)
    patches = patcher.apply_patches(tmp_path, sites, rules)
    return path.read_bytes().decode("utf-8"), patches


def test_rename_replaces_only_the_name(tmp_path, rules):
    text, [patch] = patch_source(tmp_path, """
        import pandas as pd
        for name, column in df.iteritems():  # walk columns
            pass
    """, rules)
    assert patch.status == "applied" and patch.method == "deterministic"
    assert "for name, column in df.items():  # walk columns" in text


def test_comments_survive_a_patch(tmp_path, rules, monkeypatch):
    code = """
        import pandas as pd

        def add(orders, order):
            # The original table is left untouched.
            return orders.append(order, ignore_index=True)  # keep this note
    """
    text, [patch] = patch_source(
        tmp_path, code, rules, monkeypatch=monkeypatch,
        llm_answers={"orders.append(order, ignore_index=True)":
                     "pd.concat([orders, pd.DataFrame([order])], ignore_index=True)"})
    assert patch.status == "applied"
    assert "# The original table is left untouched." in text
    assert text.rstrip().endswith(
        "return pd.concat([orders, pd.DataFrame([order])], ignore_index=True)  # keep this note")


def test_exact_span_replacement_leaves_everything_else(tmp_path, rules, monkeypatch):
    code = textwrap.dedent("""
        import pandas as pd
        a = 1;   idx = pd.Int64Index(ids, name="order_id")   ;  b = 2
        c = 3
    """)
    new = "pd.Index(ids, dtype='int64', name='order_id')"
    text, [patch] = patch_source(tmp_path, code, rules, monkeypatch=monkeypatch,
                                 llm_answers={'pd.Int64Index(ids, name="order_id")': new})
    assert patch.status == "applied"
    # Exactly the call's characters changed: odd spacing around it is untouched.
    assert text == code.replace('pd.Int64Index(ids, name="order_id")', new)


def test_several_edits_in_one_file(tmp_path, rules, monkeypatch):
    code = """
        import pandas as pd
        s = df.mad()
        ok = idx.is_monotonic
        for k, v in df.iteritems():
            pass
    """
    text, patches = patch_source(tmp_path, code, rules, monkeypatch=monkeypatch,
                                 llm_answers={"df.mad()": "(df - df.mean()).abs().mean()"})
    assert [p.status for p in patches] == ["applied"] * 3
    assert "s = (df - df.mean()).abs().mean()" in text
    assert "ok = idx.is_monotonic_increasing" in text
    assert "df.items()" in text


def test_llm_syntax_error_is_rejected(tmp_path, rules, monkeypatch):
    code = textwrap.dedent("""
        import pandas as pd
        s = df.mad()
    """)
    text, [patch] = patch_source(tmp_path, code, rules, monkeypatch=monkeypatch,
                                 llm_answers={"df.mad()": "(df - df.mean().abs("})
    assert patch.status == "failed"
    assert "syntax error" in patch.explanation
    assert text == code  # file left as it was


def test_patch_that_drops_a_comment_is_rejected(tmp_path, rules, monkeypatch):
    code = textwrap.dedent("""
        import pandas as pd
        s = df.append(
            row,  # the new row
        )
    """)
    snippet = "df.append(\n    row,  # the new row\n)"
    text, [patch] = patch_source(tmp_path, code, rules, monkeypatch=monkeypatch,
                                 llm_answers={snippet: "pd.concat([df, row])"})
    assert patch.status == "failed" and "comment" in patch.explanation
    assert text == code


def test_crlf_line_endings_are_kept(tmp_path, rules):
    text, [patch] = patch_source(tmp_path, """
        import pandas as pd
        ok = idx.is_monotonic
    """, rules, newline="\r\n")
    assert patch.status == "applied"
    assert "ok = idx.is_monotonic_increasing\r\n" in text
    assert "\n" not in text.replace("\r\n", "")


def test_aliased_rename_import_is_fixed_at_import_line(tmp_path):
    from core.state import Rule
    rules = [Rule(id="R9", old_api="pandas.old_func", new_api="pandas.new_func", change_type="rename")]
    text, patches = patch_source(tmp_path, """
        from pandas import old_func as f
        x = f(1)
    """, rules)
    assert [p.status for p in patches] == ["applied"]
    assert "from pandas import new_func as f" in text and "x = f(1)" in text


def test_work_copy_must_be_separate(tmp_path):
    with pytest.raises(ValueError):
        patcher.make_work_copy(tmp_path, tmp_path / "inside")
