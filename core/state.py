"""Shared data models passed between the orchestrator and the agents."""

from typing import Literal

from pydantic import BaseModel, Field


class Rule(BaseModel):
    """One breaking change extracted from a changelog."""

    id: str
    old_api: str
    new_api: str
    change_type: Literal["rename", "complex"]
    description: str = ""
    example_before: str = ""
    example_after: str = ""


class CallSite(BaseModel):
    """A place in the target repo that uses an old API.

    Positions follow Python's ast module: line numbers start at 1, column
    offsets start at 0 and count UTF-8 bytes.
    """

    file: str
    lineno: int
    end_lineno: int
    col_offset: int
    end_col_offset: int
    snippet: str
    rule_id: str


class Patch(BaseModel):
    """A proposed replacement for one call site."""

    call_site: CallSite
    new_code: str
    method: Literal["deterministic", "llm"]
    explanation: str = ""
    status: Literal["pending", "applied", "failed", "rolled_back"] = "pending"
    # Where the call site sits in the patched file (edits can move lines).
    new_lineno: int = 0
    new_end_lineno: int = 0
    fixed_by_fixer: bool = False


class TestFailure(BaseModel):
    """One failing test."""

    __test__ = False

    name: str
    traceback: str = ""
    category: Literal["migration", "pre_existing", "environment"] = "migration"


class TestResult(BaseModel):
    """Outcome of one pytest run."""

    __test__ = False  # stop pytest from collecting this class

    passed: bool
    exit_code: int
    num_passed: int = 0
    num_failed: int = 0
    failed_tests: list[str] = Field(default_factory=list)
    failures: list[TestFailure] = Field(default_factory=list)
    output: str = ""
    label: str = ""
    junit_path: str = ""
    timed_out: bool = False
    no_tests: bool = False  # pytest exit code 5: nothing was collected


class FixAttempt(BaseModel):
    """One pass of the retry loop for a failing file."""

    file: str
    attempt: int = Field(ge=1, le=3)
    error: str
    test_name: str = ""
    patches: list[Patch] = Field(default_factory=list)
    outcome: str = ""
    result: TestResult | None = None
    rolled_back: bool = False


class MigrationState(BaseModel):
    """Everything known about one migration run."""

    repo_path: str
    changelog_path: str
    max_retries: int = Field(default=3, ge=1, le=3)
    rules: list[Rule] = Field(default_factory=list)
    call_sites: list[CallSite] = Field(default_factory=list)
    patches: list[Patch] = Field(default_factory=list)
    baseline_result: TestResult | None = None
    latest_result: TestResult | None = None
    test_history: list[TestResult] = Field(default_factory=list)
    fix_attempts: list[FixAttempt] = Field(default_factory=list)
    rolled_back_files: list[str] = Field(default_factory=list)
    manual_fix_needed: list[str] = Field(default_factory=list)
    manual_reasons: dict[str, str] = Field(default_factory=dict)
    rules_source: str = ""
    skipped_files: list[str] = Field(default_factory=list)
    retry_rounds: int = 0
    llm_calls: int = 0
    used_cache: bool = False  # LLM answers were read from / saved to outputs/.cache
    llm_cache_hits: int = 0
    duration_seconds: float = 0.0
