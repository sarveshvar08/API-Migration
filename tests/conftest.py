import pytest

from core.state import Rule


@pytest.fixture
def rules() -> list[Rule]:
    """The demo's five pandas rules, as the Changelog Analyst would produce them."""
    return [
        Rule(id="R1", old_api="DataFrame.append", new_api="pandas.concat", change_type="complex"),
        Rule(id="R2", old_api="DataFrame.iteritems", new_api="DataFrame.items", change_type="rename"),
        Rule(id="R3", old_api="Index.is_monotonic", new_api="Index.is_monotonic_increasing",
             change_type="rename"),
        Rule(id="R4", old_api="pandas.Int64Index", new_api="pandas.Index", change_type="complex"),
        Rule(id="R5", old_api="DataFrame.mad", new_api="(df - df.mean()).abs().mean()",
             change_type="complex"),
    ]
