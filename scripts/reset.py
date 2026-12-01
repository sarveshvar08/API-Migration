"""Restore a clean state for a fresh demo, in one command:

    python scripts/reset.py               # keeps the LLM answer cache
    python scripts/reset.py --clear-cache # also deletes outputs/.cache

It deletes everything the agent generated (outputs/, Python and pytest caches),
then checks that demo_repo still matches git, since the agent only ever edits a
copy. It never touches .env, the virtual environments or your source files.
Stop the Streamlit UI first if a run is in progress.
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs"
CACHE_DIRS = ("__pycache__", ".pytest_cache")
SKIP = {".git", ".venv", ".venv-old"}


def remove(path: Path) -> bool:
    if path.is_dir():
        shutil.rmtree(path)
        return True
    if path.exists():
        path.unlink()
        return True
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Reset the API Migration Agent to a clean state")
    parser.add_argument("--clear-cache", action="store_true", help="also delete outputs/.cache")
    args = parser.parse_args()

    removed = 0
    if OUT.is_dir():
        for item in OUT.iterdir():
            if item.name == ".cache" and not args.clear_cache:
                continue
            removed += remove(item)
    OUT.mkdir(exist_ok=True)
    print(f"outputs/: removed {removed} item(s)"
          + ("" if args.clear_cache else "; kept the LLM cache (outputs/.cache)"))

    caches = 0
    for top in ROOT.iterdir():
        if top.name in SKIP or not top.is_dir():
            continue
        for name in CACHE_DIRS:
            for path in [*top.rglob(name), top / name]:
                caches += remove(path)
    for name in CACHE_DIRS:
        caches += remove(ROOT / name)
    print(f"Python/pytest caches: removed {caches} folder(s)")

    status = subprocess.run(["git", "status", "--porcelain", "--", "demo_repo"], cwd=ROOT,
                            capture_output=True, text=True)
    if status.returncode != 0:
        print("demo_repo: could not check with git")
    elif status.stdout.strip():
        print("WARNING: demo_repo differs from git (the agent never edits it, so this is a manual change):")
        print(status.stdout.rstrip())
        print("  To restore it: git restore demo_repo")
        return 1
    else:
        print("demo_repo: clean (matches git)")
    print("Clean state ready. Next: python run.py  or  .venv\\Scripts\\streamlit run ui/app.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
