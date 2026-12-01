"""Streamlit UI for the API Migration Agent.

Launch:  .venv\\Scripts\\streamlit run ui/app.py

The UI changes no agent logic. It only:
  * starts `run.py` in a subprocess with the project's .venv Python,
  * polls outputs/run_log.jsonl (written by the Orchestrator) about once a second,
  * reads the files the pipeline writes to outputs/ to show the results.

After every completed run the outputs are copied to outputs/_last_good/, so if
a later run fails (for example the LLM is down) the last good results stay on
screen for the demo.
"""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
SNAP = OUT / "_last_good"
CACHE = OUT / ".cache"
CONSOLE = OUT / "ui_console.log"
BIN = "Scripts/python.exe" if sys.platform == "win32" else "bin/python"
PYTHON = ROOT / ".venv" / BIN
MANUAL_RULES = ROOT / "examples" / "pandas_rules_manual.json"
DEMO_REPO = ROOT / "demo_repo"
DEMO_CHANGELOG = DEMO_REPO / "CHANGELOG_pandas2.md"

st.set_page_config(page_title="API Migration Agent", page_icon="🔧", layout="wide")


# =============================================================================
# Run control (one run at a time, shared by every browser tab)
# =============================================================================
@st.cache_resource
def runner() -> dict:
    return {"proc": None, "started": None, "code": None, "finished": None, "offline": False,
            "cache": False}


def is_running() -> bool:
    r = runner()
    if r["proc"] is None:
        return False
    code = r["proc"].poll()
    if code is None:
        return True
    if r["code"] is None:
        r["code"], r["finished"] = code, time.time()
    return False


def check_input(repo_text: str, changelog_text: str) -> tuple[Path | None, Path | None, list[str]]:
    """Resolve the two input paths; return them with a list of problems (empty = OK)."""
    problems: list[str] = []
    repo = Path(repo_text.strip().strip('"')).expanduser() if repo_text.strip() else None
    changelog = Path(changelog_text.strip().strip('"')).expanduser() if changelog_text.strip() else None
    if repo is None:
        problems.append("Enter the path of the repo to migrate.")
    elif not repo.is_dir():
        problems.append(f"Repo folder not found: `{repo}`")
    else:
        repo = repo.resolve()
        if repo == ROOT or repo in ROOT.parents or OUT.resolve() in [repo, *repo.parents]:
            problems.append("Pick a repo outside the agent's own folder and outputs/.")
        elif not any(p.suffix == ".py" for p in repo.rglob("*.py")):
            problems.append(f"No Python files in `{repo}`.")
    if changelog is None:
        problems.append("Enter the path of the changelog file.")
    elif not changelog.is_file():
        problems.append(f"Changelog file not found: `{changelog}`")
    else:
        changelog = changelog.resolve()
    return repo, changelog, problems


def start_run(offline_rules: bool, use_cache: bool = False, repo: Path = DEMO_REPO,
              changelog: Path = DEMO_CHANGELOG) -> None:
    r = runner()
    if is_running():
        return
    OUT.mkdir(exist_ok=True)
    args = [str(PYTHON), str(ROOT / "run.py"), "--repo", str(repo), "--changelog", str(changelog)]
    if offline_rules:
        args += ["--rules", str(MANUAL_RULES)]
    if use_cache:
        args += ["--use-cache"]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
    console = CONSOLE.open("w", encoding="utf-8")
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    # run.py builds a fresh work copy of the repo on every run; the repo itself is never edited.
    r.update(proc=subprocess.Popen(args, cwd=ROOT, stdout=console, stderr=subprocess.STDOUT, env=env,
                                   creationflags=flags),
             started=time.time(), code=None, finished=None, offline=offline_rules, cache=use_cache,
             repo=str(repo))


# =============================================================================
# Reading outputs (never raises: a half-written file must not crash the UI)
# =============================================================================
def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def read_log(folder: Path) -> list[dict]:
    entries = []
    try:
        for line in (folder / "run_log.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                pass  # line still being written
    except OSError:
        pass
    return entries


def complete(folder: Path) -> bool:
    return (folder / "migration_state.json").exists() and (folder / "report.md").exists()


def refresh_snapshot() -> None:
    """Keep a copy of the last completed run so a failed run can't wipe the demo."""
    if is_running() or not complete(OUT):
        return
    src, dst = OUT / "migration_state.json", SNAP / "migration_state.json"
    if dst.exists() and dst.stat().st_mtime >= src.stat().st_mtime:
        return
    tmp = OUT / "_last_good_tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(OUT, tmp, ignore=shutil.ignore_patterns("work_repo", "_last_good*", ".cache"))
    shutil.rmtree(SNAP, ignore_errors=True)
    tmp.rename(SNAP)


def console_tail(n: int = 40) -> str:
    try:
        return "\n".join(CONSOLE.read_text(encoding="utf-8", errors="replace").splitlines()[-n:])
    except OSError:
        return ""


def stop_reason(text: str) -> str:
    m = re.search(r"STOPPED:\s*(.+?)(?:\n\s*\n|\Z)", text, re.S)
    if m:
        return m.group(1).strip()
    tb = [ln for ln in text.splitlines() if re.match(r"\w+(Error|Exception)\b", ln)]
    return tb[-1] if tb else "The run ended with an error. See the console output below."


def old_pandas_version() -> str:
    try:
        m = re.search(r"pandas==([\d.]+)", (ROOT / "requirements-old.txt").read_text(encoding="utf-8"))
        return m.group(1) if m else "1.x"
    except OSError:
        return "1.x"


# =============================================================================
# Pipeline view built from run_log.jsonl
# =============================================================================
STAGES = [  # (key, agent shown, title)
    ("baseline", "Test Runner", "Baseline tests on old pandas"),
    ("before", "Test Runner", "Tests on new pandas, before patching"),
    ("analyst", "Changelog Analyst", "Read the changelog, extract rules"),
    ("scanner", "Repo Scanner", "Find call sites with ast"),
    ("patcher", "Patcher", "Patch a fresh copy of the repo"),
    ("after", "Test Runner", "Tests after patching"),
    ("fixer", "Fixer", "Fix loop for failing tests (max 3 tries)"),
    ("reporter", "Reporter", "Write diff and reports"),
]
KEYS = [s[0] for s in STAGES]


def stage_of(e: dict, last_test_stage: str) -> str | None:
    agent, action = e.get("agent"), str(e.get("action", ""))
    if agent == "Test Runner":
        if action == "baseline":
            return "baseline"
        if action == "before_patch":
            return "before"
        if action == "after_patch":
            return "after"
        if action.startswith(("fix_round", "after_rollback")):
            return "fixer"
        if action == "failure":
            return last_test_stage
    return {"Changelog Analyst": "analyst", "Repo Scanner": "scanner", "Patcher": "patcher",
            "Fixer": "fixer", "Reporter": "reporter"}.get(agent) or (
        "fixer" if agent == "Orchestrator" and action == "manual_fix_needed" else None)


def describe(e: dict) -> str:
    action, res = str(e.get("action", "")), e.get("result")
    if isinstance(res, dict):
        if "passed" in res and "failed" in res and action != "done":
            return f"{action}: {res['passed']} passed, {res['failed']} failed"
        if action == "failure":
            return f"✗ {res.get('test', '')}: {res.get('error', '')}"
        if "site" in res:
            how = "plain code" if res.get("method") == "deterministic" else "LLM"
            return f"{action} · {res['site']} · {how} → {res.get('new_code', '')}"
        if "outcome" in res:
            return f"{action} · {res.get('file', '')}: {res.get('outcome', '')}"
        if "reason" in res:
            return f"manual fix needed · {res.get('file', '')}: {res['reason']}"
        return f"{action}: " + ", ".join(f"{k}={v}" for k, v in res.items())
    return f"{action}: {res}" if action not in ("rule", "call site") else str(res)


def pipeline_view(entries: list[dict], running: bool, exit_code: int | None) -> list[dict]:
    lines = {k: [] for k in KEYS}
    last_test = "baseline"
    for e in entries:
        k = stage_of(e, last_test)
        if e.get("agent") == "Test Runner" and k and e.get("action") != "failure":
            last_test = k
        if k:
            lines[k].append(describe(e))
    done_all = any(e.get("agent") == "Orchestrator" and e.get("action") == "done" for e in entries)
    stopped = any(e.get("agent") == "Orchestrator" and e.get("action") == "stop" for e in entries)
    last = max((i for i, k in enumerate(KEYS) if lines[k]), default=-1)
    view = []
    for i, (key, agent, title) in enumerate(STAGES):
        if done_all or i < last:
            status = "done" if lines[key] or key != "fixer" else "skipped"
        elif i == last:
            status = ("running" if running and key == "fixer"
                      else "failed" if stopped else "done")
        elif i == last + 1 and running:
            status = "running"
        elif i == last + 1 and not running and not stopped and entries:
            status = "failed"  # the log ends before the run finished: this step never completed
        else:
            status = "pending"
        view.append({"key": key, "agent": agent, "title": title, "status": status, "lines": lines[key]})
    return view


ICON = {"done": "✅", "running": "⏳", "pending": "⚪", "failed": "❌", "skipped": "⏭️"}
COLOR = {"done": "green", "running": "blue", "pending": "gray", "failed": "red", "skipped": "gray"}


def render_pipeline(view: list[dict]) -> None:
    for s in view:
        with st.container(border=True):
            label = "not needed" if s["status"] == "skipped" else s["status"]
            st.markdown(f"{ICON[s['status']]} **{s['agent']}** · {s['title']}  \n"
                        f":{COLOR[s['status']]}[{label}]")
            if s["lines"]:
                shown = s["lines"][:6]
                st.caption("  \n".join(html.escape(x)[:140] for x in shown)
                           + (f"  \n… and {len(s['lines']) - 6} more" if len(s["lines"]) > 6 else ""))


# =============================================================================
# Metrics
# =============================================================================
def metrics_from_state(stt: dict) -> dict:
    hist = stt.get("test_history") or []
    before = next((t for t in reversed(hist) if t.get("label") == "before_patch"), None)
    after = stt.get("latest_result")
    patches = [p for p in stt.get("patches", []) if p.get("status") == "applied"]
    fixer = sum(bool(p.get("fixed_by_fixer")) for p in patches)
    return {
        "before": before, "after": after,
        "rules": len(stt.get("rules", [])),
        "rename": sum(r.get("change_type") == "rename" for r in stt.get("rules", [])),
        "complex": sum(r.get("change_type") == "complex" for r in stt.get("rules", [])),
        "sites": len(stt.get("call_sites", [])), "patched": len(patches),
        "code": sum(p.get("method") == "deterministic" and not p.get("fixed_by_fixer") for p in patches),
        "llm": sum(p.get("method") == "llm" and not p.get("fixed_by_fixer") for p in patches),
        "fixer": fixer, "secs": stt.get("duration_seconds"), "llm_calls": stt.get("llm_calls"),
        "manual": stt.get("manual_fix_needed") or [],
    }


def metrics_from_log(entries: list[dict], elapsed: float) -> dict:
    tests = {e["action"]: e["result"] for e in entries if e.get("agent") == "Test Runner"
             and isinstance(e.get("result"), dict) and "passed" in e["result"]}
    before = tests.get("before_patch")
    after_key = [k for k in tests if k == "after_patch" or k.startswith(("fix_round", "after_rollback"))]
    rules = [str(e["result"]) for e in entries if e.get("agent") == "Changelog Analyst" and e.get("action") == "rule"]
    patches = [e["result"] for e in entries if e.get("agent") == "Patcher" and isinstance(e.get("result"), dict)]
    to_tr = lambda r: {"num_passed": r["passed"], "num_failed": r["failed"]} if r else None  # noqa: E731
    return {
        "before": to_tr(before), "after": to_tr(tests[after_key[-1]]) if after_key else None,
        "rules": len(rules), "rename": sum(" rename:" in r for r in rules),
        "complex": sum(" complex:" in r for r in rules),
        "sites": sum(e.get("agent") == "Repo Scanner" and e.get("action") == "call site" for e in entries),
        "patched": sum(e.get("action") == "applied" for e in entries if e.get("agent") == "Patcher"),
        "code": sum(p.get("method") == "deterministic" for p in patches),
        "llm": sum(p.get("method") == "llm" for p in patches), "fixer": 0,
        "secs": elapsed, "llm_calls": None, "manual": [],
    }


def render_metrics(m: dict, live: bool) -> None:
    def tr(t):
        return f"{t['num_passed']}/{t['num_passed'] + t['num_failed']}" if t else "…"
    c = st.columns(5)
    delta = None
    if m["before"] and m["after"]:
        delta = f"{m['after']['num_passed'] - m['before']['num_passed']:+d} passing"
    c[0].metric("Tests passing (before → after)", f"{tr(m['before'])} → {tr(m['after'])}", delta=delta)
    c[1].metric("Rules found", m["rules"] if m["rules"] else "…",
                help="Breaking changes read from the changelog")
    c[1].caption(f"{m['rename']} rename · {m['complex']} complex")
    c[2].metric("Call sites patched", f"{m['patched']}/{m['sites']}" if m["sites"] else "…")
    c[2].caption(f"code {m['code']} · LLM {m['llm']} · Fixer {m['fixer']}")
    c[3].metric("Run time", f"{m['secs']:.1f} s" if m["secs"] is not None else "…")
    c[3].caption("so far" if live else " ")
    c[4].metric("LLM requests", m["llm_calls"] if m["llm_calls"] is not None else "…")
    c[4].caption("counted at the end" if live else " ")


# =============================================================================
# Result tabs
# =============================================================================
def colored_diff(diff: str) -> str:
    rows = []
    for ln in diff.splitlines():
        esc = html.escape(ln) or "&nbsp;"
        style = ("color:#94a3b8;font-weight:600" if ln.startswith(("+++", "---"))
                 else "background:rgba(34,197,94,.16);color:#16a34a" if ln.startswith("+")
                 else "background:rgba(239,68,68,.16);color:#dc2626" if ln.startswith("-")
                 else "color:#0ea5e9" if ln.startswith("@@") else "")
        rows.append(f"<div style='{style}'>{esc}</div>")
    return ("<div style='font-family:Consolas,Menlo,monospace;font-size:13px;line-height:1.5;white-space:pre;"
            "overflow-x:auto;border:1px solid rgba(128,128,128,.3);border-radius:8px;padding:10px'>"
            + "".join(rows) + "</div>")


def junit_cases(path: Path) -> dict[str, str]:
    cases = {}
    try:
        for tc in ET.parse(path).getroot().iter("testcase"):
            name = f"{tc.get('classname', '')}::{tc.get('name', '')}"
            status = "passed"
            for child in tc:
                if child.tag in ("failure", "error"):
                    status = "failed"
                elif child.tag == "skipped":
                    status = "skipped"
            cases[name] = status
    except Exception:
        pass
    return cases


def render_tabs(folder: Path, stt: dict) -> None:
    t_rules, t_sites, t_diff, t_tests, t_report = st.tabs(["Rules", "Call sites", "Diff", "Tests", "Report"])

    with t_rules:
        rules = stt.get("rules", [])
        st.caption(f"{len(rules)} rules · source: {stt.get('rules_source') or '-'}")
        if rules:
            st.dataframe(pd.DataFrame([{"id": r["id"], "type": r["change_type"], "old API": r["old_api"],
                                        "new API": r["new_api"], "description": r.get("description", "")}
                                       for r in rules]), hide_index=True, width="stretch")

    with t_sites:
        patches = {(p["call_site"]["file"], p["call_site"]["lineno"], p["call_site"]["col_offset"]): p
                   for p in stt.get("patches", [])}
        rows = []
        for c in stt.get("call_sites", []):
            p = patches.get((c["file"], c["lineno"], c["col_offset"]))
            how = "-" if not p else ("Fixer" if p.get("fixed_by_fixer")
                                     else "plain code" if p["method"] == "deterministic" else "LLM")
            rows.append({"location": f"{c['file']}:{c['lineno']}", "rule": c["rule_id"], "old code": c["snippet"],
                         "new code": p["new_code"] if p else "", "patched by": how,
                         "status": p["status"] if p else "not patched"})
        st.caption(f"{len(rows)} call sites found with ast")
        if rows:
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        if stt.get("skipped_files"):
            st.caption("Skipped files: " + ", ".join(stt["skipped_files"]))

    with t_diff:
        try:
            diff = (folder / "migration.diff").read_text(encoding="utf-8")
        except OSError:
            diff = ""
        if diff.strip():
            st.markdown(colored_diff(diff), unsafe_allow_html=True)
            st.download_button("Download migration.diff", diff, file_name="migration.diff")
        else:
            st.info("No diff for this run.")

    with t_tests:
        hist = stt.get("test_history", [])
        if hist:
            st.dataframe(pd.DataFrame([{"run": t.get("label"), "passed": t.get("num_passed"),
                                        "failed": t.get("num_failed"), "result": "PASS" if t.get("passed") else "FAIL"}
                                       for t in hist]), hide_index=True, width="stretch")
        junit = sorted((folder / "junit").glob("*.xml"))
        before_xml = next((p for p in junit if p.stem.endswith("before_patch")), None)
        after_xml = junit[-1] if junit else None
        if before_xml and after_xml:
            b, a = junit_cases(before_xml), junit_cases(after_xml)
            mark = {"passed": "✅ pass", "failed": "❌ fail", "skipped": "⏭️ skip"}
            table = [{"test": n, "before": mark.get(b.get(n, ""), "-"), "after": mark.get(a.get(n, ""), "-"),
                      "change": "fixed" if b.get(n) == "failed" and a.get(n) == "passed"
                      else "broken" if b.get(n) == "passed" and a.get(n) == "failed" else ""}
                     for n in sorted(set(b) | set(a))]
            st.markdown(f"**Per test** · before = `{before_xml.name}` · after = `{after_xml.name}`")
            st.dataframe(pd.DataFrame(table), hide_index=True, width="stretch")
        if stt.get("fix_attempts"):
            st.markdown("**Fixer attempts**")
            st.dataframe(pd.DataFrame([{"file": f["file"], "attempt": f["attempt"], "test": f.get("test_name", ""),
                                        "outcome": f.get("outcome", ""), "rolled back": f.get("rolled_back", False)}
                                       for f in stt["fix_attempts"]]), hide_index=True, width="stretch")

    with t_report:
        try:
            st.markdown((folder / "report.md").read_text(encoding="utf-8"))
        except OSError:
            st.info("No report for this run.")
        rep = folder / "report.html"
        if rep.exists():
            st.download_button("Download report.html", rep.read_bytes(), file_name="report.html", mime="text/html")


# =============================================================================
# Page
# =============================================================================
refresh_snapshot()
running = is_running()
r = runner()

left_h, right_h = st.columns([3, 1])
if "repo_in" not in st.session_state:
    st.session_state.repo_in = str(DEMO_REPO)
    st.session_state.changelog_in = str(DEMO_CHANGELOG)


def use_demo() -> None:
    st.session_state.repo_in = str(DEMO_REPO)
    st.session_state.changelog_in = str(DEMO_CHANGELOG)


with left_h:
    st.title("🔧 API Migration Agent")
    with st.expander("📂 Input: repo and changelog", expanded=False):
        st.text_input("Repo to migrate (folder with Python code and pytest tests)", key="repo_in",
                      disabled=running, placeholder=r"C:\path\to\your_repo")
        st.text_input("Changelog (Markdown or text file describing the breaking changes)",
                      key="changelog_in", disabled=running, placeholder=r"C:\path\to\CHANGELOG.md")
        st.button("Reset to the demo", on_click=use_demo, disabled=running)
        st.caption(f"Tests run on pandas {old_pandas_version()} (before) and 2.2.3 (after), so the repo must "
                   "use pandas and its tests must pass on the old version. The repo itself is never "
                   "edited: each run patches a fresh copy.")
    repo_path, changelog_path, input_problems = check_input(st.session_state.repo_in,
                                                            st.session_state.changelog_in)
    is_demo = repo_path == DEMO_REPO.resolve()
    target = "`demo_repo`" if is_demo else f"`{repo_path.name if repo_path else '?'}` (custom)"
    st.markdown(f"**Migration:** pandas {old_pandas_version()} → 2.2.3 on {target} · "
                "reads the changelog, patches removed APIs with `ast`, runs pytest, fixes failures, reports.")
    for problem in input_problems:
        st.error(problem)
with right_h:
    st.write("")
    offline = st.toggle("Offline rules (no changelog LLM call)", value=False, disabled=running,
                        help=f"Uses {MANUAL_RULES.relative_to(ROOT).as_posix()} instead of asking the LLM "
                             "to read the changelog. Complex patches may still use the LLM.")
    cached = len(list(CACHE.glob("*.json"))) if CACHE.is_dir() else 0
    use_cache = st.checkbox("Use cached LLM responses", value=False, disabled=running,
                            help=f"Reuses LLM answers saved in outputs/.cache ({cached} saved) and saves "
                                 "new ones, so the demo can rerun without network.")
    if st.button("⏳ Running…" if running else "▶ Run migration", type="primary", width="stretch",
                 disabled=running or bool(input_problems), key="run_btn"):
        start_run(offline, use_cache, repo_path, changelog_path)
        st.rerun()
    if offline and not is_demo:
        st.caption("⚠️ Offline rules are the demo's pandas rules, not read from your changelog.")

if use_cache and not running:
    st.warning(f"🗄️ **Using cached LLM responses** from `outputs/.cache` ({cached} saved). "
               "Prompts seen before are answered from disk, not by Gemini or Groq.")


@st.fragment(run_every=1.0 if running else None)
def live_area() -> None:
    now_running = is_running()
    if running and not now_running:
        st.rerun(scope="app")  # the run just ended: redraw everything once
    rr = runner()
    entries = read_log(OUT)
    view = pipeline_view(entries, now_running, rr["code"])

    # Results come from the finished run in outputs/, else from the last good copy.
    folder = OUT if (not now_running and complete(OUT)) else (SNAP if complete(SNAP) else None)
    stt = (read_json(folder / "migration_state.json") or {}) if folder else {}

    if now_running:
        elapsed = time.time() - rr["started"]
        st.info(f"⏳ Migration running… {elapsed:.0f} s · fresh copy of "
                f"`{Path(rr.get('repo') or DEMO_REPO).name}` · "
                f"{'offline rules' if rr['offline'] else 'LLM reads the changelog'}")
        if rr.get("cache"):
            st.warning("🗄️ **Using cached LLM responses** (outputs/.cache) for this run.")
        render_metrics(metrics_from_log(entries, elapsed), live=True)
    else:
        finished = any(e.get("agent") == "Orchestrator" and e.get("action") == "done" for e in entries)
        if rr["code"] not in (None, 0):
            tail = console_tail()
            st.error(f"**The last run stopped (exit code {rr['code']}).** {stop_reason(tail)}")
            with st.expander("Console output"):
                st.code(tail or "(no output)", language=None)
        elif entries and not finished:
            st.error("**The last run stopped before it finished** (it was started outside this page, "
                     "so its console output is not available here). The results below are from the last "
                     "completed run.")
        if stt:
            if stt.get("used_cache"):
                st.warning(f"🗄️ **This run used cached LLM responses:** {stt.get('llm_cache_hits', 0)} "
                           f"answers from outputs/.cache, {stt.get('llm_calls', 0)} live LLM requests.")
            render_metrics(metrics_from_state(stt), live=False)

    col_l, col_r = st.columns([2, 3], gap="large")
    with col_l:
        st.subheader("Agent pipeline")
        if not entries and not now_running:
            st.caption("No run log yet. Press **Run migration**.")
        render_pipeline(view)

    with col_r:
        st.subheader("Results")
        if folder is None:
            st.info("No completed run yet." if not now_running else "Results appear when the run finishes.")
            return
        if folder == SNAP:
            when = datetime.fromtimestamp((SNAP / "migration_state.json").stat().st_mtime).strftime("%H:%M:%S")
            st.caption(f"Showing the last completed run (finished {when})"
                       + (" while the new run works." if now_running else "."))
        if stt.get("manual_fix_needed") and not now_running:
            st.warning("Manual fix needed: " + "; ".join(
                f"`{f}`: {stt.get('manual_reasons', {}).get(f, '')}" for f in stt["manual_fix_needed"]))
        render_tabs(folder, stt)


live_area()
