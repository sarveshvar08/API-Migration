"""Test Runner: run pytest, save JUnit XML and classify the failures."""

import os
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from core.state import TestFailure, TestResult

ENVIRONMENT_ERRORS = ("PermissionError", "MemoryError", "ConnectionError", "No space left on device")


def classify(name: str, traceback: str, baseline_failed: set[str], library: str) -> str:
    if name in baseline_failed:
        return "pre_existing"
    missing = re.search(r"ModuleNotFoundError: No module named '([\w.]+)'", traceback)
    # A missing submodule of the migrated library is a migration problem.
    if missing and missing.group(1).split(".")[0] != library:
        return "environment"
    if any(f"E   {error}" in traceback or f"{error}:" in traceback for error in ENVIRONMENT_ERRORS):
        return "environment"
    return "migration"


def run_tests(
    python: Path,
    repo: Path,
    *,
    label: str = "tests",
    junit_path: Path | None = None,
    strict: bool = False,
    baseline_failed: set[str] = frozenset(),
    library: str = "pandas",
    timeout: int = 120,
) -> TestResult:
    """Run the tests; `strict` turns DeprecationWarning into an error."""
    with tempfile.TemporaryDirectory() as tmp:
        report = junit_path.resolve() if junit_path else Path(tmp) / "report.xml"
        report.parent.mkdir(parents=True, exist_ok=True)
        report.unlink(missing_ok=True)
        command = [str(python), "-m", "pytest", "-q", "-p", "no:cacheprovider",
                   "--tb=long", f"--junitxml={report}"]
        if strict:
            command += ["-W", "error::DeprecationWarning"]

        def broken(code: int, output: str, **flags) -> TestResult:
            failure = TestFailure(name="<pytest>", traceback=output[-4000:], category="environment")
            return TestResult(passed=False, exit_code=code, num_failed=1, failed_tests=["<pytest>"],
                              failures=[failure], output=output, label=label, **flags)

        try:
            run = subprocess.run(
                command, cwd=repo, capture_output=True, text=True, errors="replace",
                timeout=timeout, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            )
        except subprocess.TimeoutExpired:
            return broken(-1, f"pytest timed out after {timeout}s", timed_out=True)

        output = run.stdout + run.stderr
        if run.returncode == 5:  # pytest: no tests were collected
            return broken(5, output or "pytest collected no tests", no_tests=True)
        num_passed, failures = 0, []
        if report.exists():
            for case in ET.parse(report).getroot().iter("testcase"):
                problem = case.find("failure")
                if problem is None:
                    problem = case.find("error")
                if problem is not None:
                    name = f"{case.get('classname')}::{case.get('name')}".lstrip(":")
                    trace = f"{problem.get('message', '')}\n{problem.text or ''}"
                    failures.append(TestFailure(
                        name=name, traceback=trace,
                        category=classify(name, trace, baseline_failed, library),
                    ))
                elif case.find("skipped") is None:
                    num_passed += 1
        if run.returncode != 0 and not failures:
            return broken(run.returncode, output)

    return TestResult(
        passed=run.returncode == 0,
        exit_code=run.returncode,
        num_passed=num_passed,
        num_failed=len(failures),
        failed_tests=[f.name for f in failures],
        failures=failures,
        output=output,
        label=label,
        junit_path=str(report) if junit_path else "",
    )
