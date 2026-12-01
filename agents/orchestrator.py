"""Orchestrator: run the agents, drive the fix loop and log every step."""

import json
import shutil
import time
from datetime import datetime
from pathlib import Path

from agents import changelog_analyst, fixer, patcher, reporter, scanner
from agents.test_runner import run_tests
from core import llm
from core.llm import LLMError
from core.state import FixAttempt, MigrationState, Patch, TestFailure, TestResult


class PipelineError(RuntimeError):
    """The run cannot continue."""


class RunLog:
    """Print each step and append it to a JSON lines file for a future UI."""

    def __init__(self, path: Path):
        self.path = path
        path.write_text("", encoding="utf-8")

    def __call__(self, agent: str, action: str, result) -> None:
        entry = {"time": datetime.now().astimezone().isoformat(timespec="seconds"),
                 "agent": agent, "action": action, "result": result}
        with self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(entry) + "\n")
        text = result if isinstance(result, str) else ", ".join(f"{k}={v}" for k, v in result.items())
        print(f"{entry['time'][11:19]}  {agent:<17}  {action}: {text}", flush=True)


class Migration:
    def __init__(self, state: MigrationState, *, old_python: Path, new_python: Path,
                 output_dir: Path, library: str, rules_file: Path | None = None,
                 timeout: int = 120):
        self.state = state
        self.repo = Path(state.repo_path)
        self.old_python, self.new_python = old_python, new_python
        self.out = output_dir
        self.work = output_dir / "work_repo"
        self.library, self.rules_file, self.timeout = library, rules_file, timeout
        output_dir.mkdir(parents=True, exist_ok=True)
        shutil.rmtree(output_dir / "junit", ignore_errors=True)
        # A stopped run must not leave an older report that looks current.
        for name in ("report.md", "report.html", "migration.diff"):
            (output_dir / name).unlink(missing_ok=True)
        self.log = RunLog(output_dir / "run_log.jsonl")

    def test(self, label: str, python: Path, repo: Path, strict: bool = True) -> TestResult:
        baseline = self.state.baseline_result
        number = len(self.state.test_history) + 1
        result = run_tests(
            python, repo, label=label, strict=strict, library=self.library, timeout=self.timeout,
            junit_path=self.out / "junit" / f"{number:02d}_{label}.xml",
            baseline_failed=set(baseline.failed_tests) if baseline else set(),
        )
        if baseline is None:  # failures on the old environment predate the migration
            for failure in result.failures:
                if failure.category == "migration":
                    failure.category = "pre_existing"
        self.state.test_history.append(result)
        self.log("Test Runner", label, {"passed": result.num_passed, "failed": result.num_failed})
        if result.timed_out:
            self.log("Orchestrator", "stop", f"tests timed out after {self.timeout}s ({label})")
            raise PipelineError(
                f"Test timeout: pytest did not finish within {self.timeout} s during '{label}'. "
                "A patch may have caused an endless loop, or the suite is slow: "
                "raise the limit with --timeout SECONDS.")
        if result.no_tests:
            self.log("Orchestrator", "stop", f"no tests found in {repo}")
            raise PipelineError(
                f"No tests found in {repo}. The agent uses the test suite to prove each patch, "
                "so the repo needs pytest tests (test_*.py files, or testpaths in pytest.ini).")
        for failure in result.failures:
            error = next((line for line in failure.traceback.splitlines() if line.strip()), "")
            self.log("Test Runner", "failure",
                     {"test": failure.name, "category": failure.category, "error": error[:90]})
        return result

    def _record_figures(self) -> None:
        self.state.llm_calls = llm.request_count - self.first_request
        self.state.llm_cache_hits = llm.cache_hits - self.first_hit
        self.state.duration_seconds = time.monotonic() - self.started

    def run(self) -> None:
        self.started, self.first_request = time.monotonic(), llm.request_count
        self.first_hit = llm.cache_hits
        if self.state.used_cache:
            self.log("Orchestrator", "LLM cache", "using cached LLM responses from outputs/.cache")
        try:
            self._run()
        finally:
            self._record_figures()
            (self.out / "migration_state.json").write_text(
                self.state.model_dump_json(indent=2), encoding="utf-8")

    def _run(self) -> None:
        state = self.state
        state.baseline_result = self.test("baseline", self.old_python, self.repo, strict=False)
        if not state.baseline_result.passed:
            failed = state.baseline_result.failed_tests
            self.log("Orchestrator", "stop", "baseline tests failed on the old environment")
            raise PipelineError(
                f"Baseline failing: {len(failed)} test(s) already fail on the OLD library version "
                f"({', '.join(failed[:5])}{', ...' if len(failed) > 5 else ''}). Results after the "
                "migration could not be trusted, so nothing was patched. Fix these tests first.\n"
                + state.baseline_result.output[-2000:])
        self.test("before_patch", self.new_python, self.repo)

        state.rules_source = (f"hand-written file {self.rules_file.name} (no LLM)"
                              if self.rules_file else "LLM analysis of the changelog")
        if self.rules_file:
            state.rules = changelog_analyst.load_rules(self.rules_file)
            self.log("Changelog Analyst", "skipped", "hand-written rules loaded, no LLM call")
        else:
            state.rules = changelog_analyst.analyse_changelog(Path(state.changelog_path), self.library)
        changelog_analyst.save_rules(state.rules, self.out / "rules.json")
        for rule in state.rules:
            self.log("Changelog Analyst", "rule",
                     f"{rule.id} {rule.change_type}: {rule.old_api} -> {rule.new_api}")

        state.call_sites, skipped = scanner.scan_repo(self.repo, state.rules, self.library)
        scanner.save_call_sites(state.call_sites, self.out / "call_sites.json")
        for site in state.call_sites:
            self.log("Repo Scanner", "call site", f"{site.rule_id} {site.file}:{site.lineno} {site.snippet}")
        state.skipped_files = skipped
        for item in skipped:
            self.log("Repo Scanner", "skipped file", item)

        patcher.make_work_copy(self.repo, self.work)
        state.patches = patcher.apply_patches(self.work, state.call_sites, state.rules)
        for patch in state.patches:
            site = patch.call_site
            self.log("Patcher", patch.status, {
                "site": f"{site.file}:{site.lineno}", "method": patch.method,
                "new_code": patch.new_code, "note": patch.explanation[:120]})

        state.latest_result = self.test("after_patch", self.new_python, self.work)
        self._fix_loop()
        self._report()

    def _by_file(self, result: TestResult) -> dict[str, list[tuple[TestFailure, Patch]]]:
        """Migration failures grouped by the file still open for fixing."""
        grouped: dict[str, list[tuple[TestFailure, Patch]]] = {}
        for failure in result.failures:
            if failure.category != "migration" or not self.state.patches:
                continue
            # Attribute against every patch first, so a failure belonging to a
            # closed file is never reassigned to another one.
            found = fixer.attribute(failure, self.state.patches, self.work)
            if found and found[0] not in self.state.manual_fix_needed:
                grouped.setdefault(found[0], []).append((failure, found[1]))
        return grouped

    def _give_up(self, file: str, reason: str) -> bool:
        """Mark a file for manual work; restore it if any fix was attempted."""
        attempts = [a for a in self.state.fix_attempts if a.file == file]
        self.state.manual_fix_needed.append(file)
        self.state.manual_reasons[file] = reason
        if attempts:
            shutil.copyfile(self.repo / file, self.work / file)
            self.state.rolled_back_files.append(file)
            attempts[-1].rolled_back = True
            for patch in self.state.patches:
                if patch.call_site.file == file:
                    patch.status = "rolled_back"
        self.log("Orchestrator", "manual_fix_needed",
                 {"file": file, "reason": reason, "restored": bool(attempts)})
        return bool(attempts)

    def _fix_loop(self) -> None:
        state = self.state
        rules = {rule.id: rule for rule in state.rules}
        history: dict[str, list[str]] = {}
        seen: dict[str, set[tuple[str, str]]] = {}
        round_number = 0

        while failing := self._by_file(state.latest_result):
            round_number += 1
            tried: list[FixAttempt] = []
            stop: dict[str, str] = {}
            restored = False

            for file, items in failing.items():
                failure, patch = items[0]
                number = 1 + sum(a.file == file for a in state.fix_attempts)
                if number > state.max_retries:
                    restored |= self._give_up(file, f"still failing after {state.max_retries} attempts")
                    continue
                try:
                    fix = fixer.propose_fix(self.work, patch, rules[patch.call_site.rule_id],
                                            failure, history.get(file, []))
                except LLMError as exc:
                    restored |= self._give_up(file, f"LLM unavailable: {str(exc).splitlines()[-1][:100]}")
                    continue

                attempt = FixAttempt(file=file, attempt=number, test_name=failure.name,
                                     error=failure.traceback[-4000:])
                state.fix_attempts.append(attempt)
                tried.append(attempt)
                key = (fix.old_code.strip(), fix.new_code.strip())
                if key in seen.setdefault(file, set()):
                    attempt.outcome = stop[file] = "same fix returned twice"
                else:
                    seen[file].add(key)
                    problem = fixer.apply_fix(self.work, patch, fix, state.patches)
                    attempt.outcome = f"rejected: {problem}" if problem else "applied"
                    attempt.patches.append(Patch(
                        call_site=patch.call_site, new_code=fix.new_code, method="llm",
                        explanation=fix.explanation, status="failed" if problem else "applied",
                        new_lineno=patch.new_lineno, new_end_lineno=patch.new_end_lineno))
                    if not problem:
                        # The original patch entry now reflects the corrected code.
                        patch.status, patch.new_code = "applied", fix.new_code
                        patch.fixed_by_fixer = True
                    history.setdefault(file, []).append(
                        f"- replaced {fix.old_code!r} with {fix.new_code!r}: {attempt.outcome}")
                self.log("Fixer", f"attempt {number}/{state.max_retries}", {
                    "file": file, "test": failure.name, "new_code": fix.new_code,
                    "outcome": attempt.outcome})

            if not tried and not restored:
                continue  # files were only marked; re-group without them

            if tried:
                state.retry_rounds += 1
            state.latest_result = self.test(f"fix_round_{round_number}", self.new_python, self.work)
            still_failing = self._by_file(state.latest_result)
            restored = False
            for attempt in tried:
                attempt.result = state.latest_result
                if attempt.file not in still_failing:
                    self.log("Fixer", "fixed", attempt.file)
                elif attempt.file in stop:
                    restored |= self._give_up(attempt.file, stop[attempt.file])
                elif attempt.attempt >= state.max_retries:
                    restored |= self._give_up(
                        attempt.file, f"still failing after {state.max_retries} attempts")
            if restored:
                state.latest_result = self.test(
                    f"after_rollback_{round_number}", self.new_python, self.work)

    def _report(self) -> None:
        after = self.state.latest_result
        reporter.write_report(self.state, self.work, self.out, self._record_figures)
        self.log("Reporter", "written", "report.md, report.html, migration.diff")
        self.log("Orchestrator", "done", {
            "passed": after.num_passed, "failed": after.num_failed,
            "fix_attempts": len(self.state.fix_attempts),
            "manual_fix_needed": self.state.manual_fix_needed})
