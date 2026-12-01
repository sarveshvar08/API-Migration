"""Unit tests for agents/scanner.py (no LLM, no pandas needed)."""

import textwrap
from pathlib import Path

from agents.scanner import scan_repo, scan_source


def scan(code: str, rules) -> list:
    return scan_source(textwrap.dedent(code), "m.py", rules, "pandas")


def by_rule(sites) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for site in sites:
        found.setdefault(site.rule_id, []).append(site.snippet)
    return found


def test_alias_import_pd(rules):
    sites = scan("""
        import pandas as pd
        idx = pd.Int64Index([1, 2])
    """, rules)
    assert by_rule(sites) == {"R4": ["pd.Int64Index([1, 2])"]}


def test_alias_import_unusual_name(rules):
    sites = scan("""
        import pandas as pnd
        idx = pnd.Int64Index([1, 2], name="id")
    """, rules)
    assert by_rule(sites) == {"R4": ['pnd.Int64Index([1, 2], name="id")']}


def test_plain_import_without_alias(rules):
    sites = scan("""
        import pandas
        idx = pandas.Int64Index([3])
    """, rules)
    assert by_rule(sites) == {"R4": ["pandas.Int64Index([3])"]}


def test_from_import_with_alias(rules):
    sites = scan("""
        from pandas import Int64Index as I64
        idx = I64([1])
    """, rules)
    # The import line and the call are both reported.
    assert sorted(by_rule(sites)["R4"]) == ["I64([1])", "Int64Index as I64"]


def test_methods_and_properties_found(rules):
    sites = scan("""
        import pandas as pd

        def f(df, idx):
            for name, col in df.iteritems():
                pass
            spread = df.mad()
            return idx.is_monotonic, df.append({"a": 1}, ignore_index=True)
    """, rules)
    assert by_rule(sites) == {
        "R2": ["df.iteritems"],
        "R5": ["df.mad()"],
        "R3": ["idx.is_monotonic"],
        "R1": ['df.append({"a": 1}, ignore_index=True)'],
    }


def test_builtin_decoys_ignored(rules):
    sites = scan("""
        import pandas as pd

        def f():
            ids = []
            ids.append(1)
            counts = {"a": 1}
            for key, value in counts.items():
                pass
            [].append(2)
            return ids
    """, rules)
    assert sites == []


def test_member_rules_need_library_import(rules):
    # Without a pandas import, df.append could be anything: not flagged.
    sites = scan("""
        def f(df):
            return df.append(1)
    """, rules)
    assert sites == []


def test_exact_span_matches_snippet(rules):
    code = textwrap.dedent("""
        import pandas as pd
        x = 1; y = pd.Int64Index([1])  # trailing comment
    """)
    [site] = scan_source(code, "m.py", rules, "pandas")
    line = code.splitlines()[site.lineno - 1].encode()
    assert line[site.col_offset:site.end_col_offset].decode() == site.snippet == "pd.Int64Index([1])"
    assert site.lineno == site.end_lineno == 3


def test_multiline_call_span(rules):
    sites = scan("""
        import pandas as pd
        df = df.append(
            row,
            ignore_index=True,
        )
    """, rules)
    [site] = sites
    assert (site.lineno, site.end_lineno) == (3, 6)
    assert site.snippet.startswith("df.append(") and site.snippet.endswith(")")


def test_unicode_column_offsets_are_bytes(rules):
    code = 'import pandas as pd\nname = "café"; idx = pd.Int64Index([1])\n'
    [site] = scan_source(code, "m.py", rules, "pandas")
    line = code.splitlines()[1].encode("utf-8")
    assert line[site.col_offset:site.end_col_offset].decode() == "pd.Int64Index([1])"


def test_scan_repo_skips_broken_file(tmp_path: Path, rules):
    (tmp_path / "good.py").write_text("import pandas as pd\npd.Int64Index([1])\n", encoding="utf-8")
    (tmp_path / "bad.py").write_text("def broken(:\n", encoding="utf-8")
    sites, skipped = scan_repo(tmp_path, rules, "pandas")
    assert [s.file for s in sites] == ["good.py"]
    assert len(skipped) == 1 and skipped[0].startswith("bad.py: syntax error at line 1")
