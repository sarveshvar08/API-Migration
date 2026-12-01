"""Read-only viewer of one recorded API Migration Agent run, for Streamlit in Snowflake.

The live pipeline needs two local Python environments, pytest and outbound
calls to the LLM, which Streamlit in Snowflake does not provide. This viewer
shows a run that already happened, from data bundled at build time
(snowflake/build_viewer.py). It reads nothing else and calls nothing.

Locally:  .venv\\Scripts\\streamlit run snowflake/viewer.py   (reads run_data.json)
"""

import html
import json
from pathlib import Path

import streamlit as st

try:
    DATA  # injected by the one-line bootstrap in streamlit_app.py
except NameError:
    DATA = json.loads((Path(__file__).parent / "run_data.json").read_text(encoding="utf-8"))

STATE, LOG = DATA["state"], DATA["log"]
st.set_page_config(page_title="API Migration Agent", page_icon="🔧", layout="wide")

STAGES = [
    ("baseline", "Test Runner", "Baseline tests on old pandas"),
    ("before", "Test Runner", "Tests on new pandas, before patching"),
    ("analyst", "Changelog Analyst", "Read the changelog, extract rules"),
    ("scanner", "Repo Scanner", "Find call sites with ast"),
    ("patcher", "Patcher", "Patch a fresh copy of demo_repo"),
    ("after", "Test Runner", "Tests after patching"),
    ("fixer", "Fixer", "Fix loop for failing tests (max 3 tries)"),
    ("reporter", "Reporter", "Write diff and reports"),
]


def stage_of(e, last_test):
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
            return last_test
    if agent == "Orchestrator" and action == "manual_fix_needed":
        return "fixer"
    return {"Changelog Analyst": "analyst", "Repo Scanner": "scanner", "Patcher": "patcher",
            "Fixer": "fixer", "Reporter": "reporter"}.get(agent)


def describe(e):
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
    return str(res) if action in ("rule", "call site") else f"{action}: {res}"


def colored_diff(diff):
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


# ---------------------------------------------------------------- header
st.title("🔧 API Migration Agent")
st.markdown(f"**Migration:** pandas {DATA['old_pandas']} → 2.2.3 on `demo_repo` · reads the changelog, "
            "patches removed APIs with `ast`, runs pytest, fixes failures, reports.")
st.info(f"Viewer: this page shows a recorded run from {DATA['recorded']}. Running the migration needs two local "
        "Python environments and pytest, so live runs happen in the local app (`streamlit run ui/app.py`).")

# ---------------------------------------------------------------- metrics
hist = STATE.get("test_history") or []
before = next((t for t in reversed(hist) if t.get("label") == "before_patch"), None)
after = STATE.get("latest_result")
applied = [p for p in STATE.get("patches", []) if p.get("status") == "applied"]
rules = STATE.get("rules", [])


def tr(t):
    return f"{t['num_passed']}/{t['num_passed'] + t['num_failed']}" if t else "-"


c = st.columns(5)
c[0].metric("Tests passing (before → after)", f"{tr(before)} → {tr(after)}",
            delta=f"{after['num_passed'] - before['num_passed']:+d} passing" if before and after else None)
c[1].metric("Rules found", len(rules))
c[1].caption(f"{sum(r['change_type'] == 'rename' for r in rules)} rename · "
             f"{sum(r['change_type'] == 'complex' for r in rules)} complex")
c[2].metric("Call sites patched", f"{len(applied)}/{len(STATE.get('call_sites', []))}")
fixer = sum(bool(p.get("fixed_by_fixer")) for p in applied)
c[2].caption(f"code {sum(p['method'] == 'deterministic' and not p.get('fixed_by_fixer') for p in applied)} · "
             f"LLM {sum(p['method'] == 'llm' and not p.get('fixed_by_fixer') for p in applied)} · Fixer {fixer}")
c[3].metric("Run time", f"{STATE.get('duration_seconds', 0):.1f} s")
c[4].metric("LLM requests", STATE.get("llm_calls", 0))
if STATE.get("manual_fix_needed"):
    st.warning("Manual fix needed: " + ", ".join(STATE["manual_fix_needed"]))

# ---------------------------------------------------------------- body
left, right = st.columns([2, 3], gap="large")
with left:
    st.subheader("Agent pipeline")
    lines = {s[0]: [] for s in STAGES}
    last_test = "baseline"
    for e in LOG:
        k = stage_of(e, last_test)
        if e.get("agent") == "Test Runner" and k and e.get("action") != "failure":
            last_test = k
        if k:
            lines[k].append(describe(e))
    for key, agent, title in STAGES:
        status = "✅ done" if lines[key] else "⏭️ not needed"
        body = "  \n".join(html.escape(x)[:140] for x in lines[key][:6])
        more = f"  \n… and {len(lines[key]) - 6} more" if len(lines[key]) > 6 else ""
        with st.expander(f"{status.split()[0]} {agent} · {title}", expanded=key in ("patcher", "fixer")):
            st.caption((body + more) if body else "Not needed in this run.")

with right:
    st.subheader("Results")
    t_rules, t_sites, t_diff, t_tests, t_report = st.tabs(["Rules", "Call sites", "Diff", "Tests", "Report"])
    with t_rules:
        st.caption(f"{len(rules)} rules · source: {STATE.get('rules_source') or '-'}")
        st.dataframe([{"id": r["id"], "type": r["change_type"], "old API": r["old_api"], "new API": r["new_api"],
                       "description": r.get("description", "")} for r in rules], use_container_width=True)
    with t_sites:
        by_site = {(p["call_site"]["file"], p["call_site"]["lineno"], p["call_site"]["col_offset"]): p
                   for p in STATE.get("patches", [])}
        rows = []
        for s in STATE.get("call_sites", []):
            p = by_site.get((s["file"], s["lineno"], s["col_offset"]))
            how = "-" if not p else ("Fixer" if p.get("fixed_by_fixer")
                                     else "plain code" if p["method"] == "deterministic" else "LLM")
            rows.append({"location": f"{s['file']}:{s['lineno']}", "rule": s["rule_id"], "old code": s["snippet"],
                         "new code": p["new_code"] if p else "", "patched by": how,
                         "status": p["status"] if p else "not patched"})
        st.dataframe(rows, use_container_width=True)
    with t_diff:
        if DATA["diff"].strip():
            st.markdown(colored_diff(DATA["diff"]), unsafe_allow_html=True)
        else:
            st.info("No diff in this run.")
    with t_tests:
        st.dataframe([{"run": t.get("label"), "passed": t.get("num_passed"), "failed": t.get("num_failed"),
                       "result": "PASS" if t.get("passed") else "FAIL"} for t in hist], use_container_width=True)
        b, a = DATA["junit_before"], DATA["junit_after"]
        mark = {"passed": "✅ pass", "failed": "❌ fail", "skipped": "⏭️ skip"}
        if b and a:
            st.markdown("**Per test, before → after**")
            st.dataframe([{"test": n, "before": mark.get(b.get(n), "-"), "after": mark.get(a.get(n), "-"),
                           "change": "fixed" if b.get(n) == "failed" and a.get(n) == "passed" else ""}
                          for n in sorted(set(b) | set(a))], use_container_width=True)
        if STATE.get("fix_attempts"):
            st.markdown("**Fixer attempts**")
            st.dataframe([{"file": f["file"], "attempt": f["attempt"], "test": f.get("test_name", ""),
                           "outcome": f.get("outcome", "")} for f in STATE["fix_attempts"]], use_container_width=True)
    with t_report:
        st.markdown(DATA["report_md"])
