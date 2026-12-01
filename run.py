"""Command-line entry point: python run.py"""

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BIN = "Scripts/python.exe" if sys.platform == "win32" else "bin/python"
NEW_PYTHON = ROOT / ".venv" / BIN
OLD_PYTHON = ROOT / ".venv-old" / BIN


def main() -> int:
    # Re-launch inside .venv so a plain "python run.py" works.
    if NEW_PYTHON.exists() and Path(sys.prefix).resolve() != (ROOT / ".venv").resolve():
        return subprocess.call([str(NEW_PYTHON), str(Path(__file__).resolve()), *sys.argv[1:]])

    from agents.orchestrator import Migration, PipelineError
    from agents.reporter import summary_table
    from core import llm
    from core.llm import LLMError
    from core.state import MigrationState

    parser = argparse.ArgumentParser(description="API Migration Agent")
    parser.add_argument("--repo", type=Path, default=ROOT / "demo_repo")
    parser.add_argument("--changelog", type=Path, help="default: <repo>/CHANGELOG_pandas2.md")
    parser.add_argument("--library", default="pandas")
    parser.add_argument("--rules", type=Path, help="use hand-written rules instead of the LLM")
    parser.add_argument("--old-python", type=Path, default=OLD_PYTHON)
    parser.add_argument("--new-python", type=Path, default=NEW_PYTHON)
    parser.add_argument("--timeout", type=int, default=120, help="seconds per pytest run")
    parser.add_argument("--use-cache", action="store_true",
                        help="reuse LLM answers saved in outputs/.cache (and save new ones), "
                             "so a demo can rerun without network")
    args = parser.parse_args()

    cache_dir = ROOT / "outputs" / ".cache"
    has_cache = args.use_cache and any(cache_dir.glob("*.json"))
    if not llm.has_api_key():
        if args.rules or has_cache:
            print("WARNING: no LLM API key in .env. "
                  + ("Only cached LLM answers can be used." if has_cache else
                     "Complex rules that need the LLM will not be patched."))
        else:
            print(f"STOPPED: Missing API key. {llm.missing_key_message()}")
            print("  or: python run.py --rules examples/pandas_rules_manual.json")
            return 2
    if args.use_cache:
        llm.enable_cache(cache_dir)

    repo = args.repo.resolve()
    state = MigrationState(
        repo_path=str(repo),
        changelog_path=str((args.changelog or repo / "CHANGELOG_pandas2.md").resolve()),
        used_cache=args.use_cache,
    )
    print("API Migration Agent")
    print(f"repo: {repo}")
    if args.use_cache:
        print(f"Using cached LLM responses: {cache_dir} ({len(list(cache_dir.glob('*.json')))} saved)")
    if not repo.is_dir():
        print(f"\nSTOPPED: Repo not found: {repo}")
        return 1
    try:
        Migration(
            state,
            old_python=args.old_python.absolute(),
            new_python=args.new_python.absolute(),
            output_dir=ROOT / "outputs",
            library=args.library,
            rules_file=args.rules.resolve() if args.rules else None,
            timeout=args.timeout,
        ).run()
    except LLMError as exc:
        print(f"\nSTOPPED: {exc}")
        print("\nCheck the keys in .env, or run without the changelog LLM call:")
        print("  python run.py --rules examples/pandas_rules_manual.json")
        print("or rerun saved answers: python run.py --use-cache")
        return 2
    except (PipelineError, OSError, ValueError) as exc:
        print(f"\nSTOPPED: {exc}")
        return 1
    print()
    print(summary_table(state))
    print(f"Report: {ROOT / 'outputs' / 'report.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
