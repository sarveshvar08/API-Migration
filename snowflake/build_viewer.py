"""Bundle the last completed run + viewer.py into snowflake/streamlit_app.py.

streamlit_app.py is ONE line of Python (code and data compressed), so it can be
pasted into the Snowsight Streamlit editor without uploading any files.
Local file paths are made relative before bundling.

Usage:  .venv\\Scripts\\python snowflake/build_viewer.py
"""

import base64
import json
import re
import xml.etree.ElementTree as ET
import zlib
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
OUT = ROOT / "outputs"
SRC = OUT if (OUT / "report.md").exists() else OUT / "_last_good"


def junit(path):
    cases = {}
    if path and path.exists():
        for tc in ET.parse(path).getroot().iter("testcase"):
            status = "passed"
            for child in tc:
                status = "failed" if child.tag in ("failure", "error") else "skipped" if child.tag == "skipped" else status
            cases[f"{tc.get('classname', '')}::{tc.get('name', '')}"] = status
    return cases


def scrub(text: str) -> str:
    """Make absolute local paths relative so no machine details leave the PC."""
    for p in {str(ROOT), str(ROOT).replace("\\", "/"), str(ROOT).replace("\\", "\\\\")}:
        text = text.replace(p + "\\\\", "").replace(p + "\\", "").replace(p + "/", "").replace(p, ".")
    return re.sub(r"[A-Za-z]:\\\\?Users\\\\?[^\\\"'/ ]+", "~", text)


state = json.loads((SRC / "migration_state.json").read_text(encoding="utf-8"))
for t in state.get("test_history", []) + [state.get("baseline_result") or {}, state.get("latest_result") or {}]:
    t["output"] = ""
    for f in t.get("failures", []):
        f["traceback"] = f.get("traceback", "")[-300:]
for a in state.get("fix_attempts", []):
    a["error"] = a.get("error", "")[-300:]
    a["result"] = None

xmls = sorted((SRC / "junit").glob("*.xml"))
data = {
    "state": state,
    "log": [json.loads(x) for x in (SRC / "run_log.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()],
    "diff": (SRC / "migration.diff").read_text(encoding="utf-8"),
    "report_md": (SRC / "report.md").read_text(encoding="utf-8"),
    "junit_before": junit(next((p for p in xmls if p.stem.endswith("before_patch")), None)),
    "junit_after": junit(xmls[-1] if xmls else None),
    "old_pandas": (re.search(r"pandas==([\d.]+)", (ROOT / "requirements-old.txt").read_text()) or [None, "1.x"])[1],
    "recorded": datetime.fromtimestamp((SRC / "migration_state.json").stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
}
data = json.loads(scrub(json.dumps(data)))
(HERE / "run_data.json").write_text(json.dumps(data, indent=1), encoding="utf-8")

payload = json.dumps({"code": (HERE / "viewer.py").read_text(encoding="utf-8"), "data": data})
blob = base64.b64encode(zlib.compress(payload.encode("utf-8"), 9)).decode("ascii")
line = ("import base64,zlib,json;P=json.loads(zlib.decompress(base64.b64decode('" + blob + "')));"
        "exec(P['code'],{'DATA':P['data'],'__name__':'__main__'})\n")
(HERE / "streamlit_app.py").write_text(line, encoding="utf-8")
print(f"source: {SRC.relative_to(ROOT)}  streamlit_app.py: {len(line):,} chars")
