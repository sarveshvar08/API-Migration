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
    from core.llm import LLMError
    from core.state import MigrationState

    parser = argparse.ArgumentParser(description="API Migration Agent")
    parser.add_argument("--repo", type=Path, default=ROOT / "demo_repo")
    parser.add_argument("--changelog", type=Path, help="default: <repo>/CHANGELOG_pandas2.md")
    parser.add_argument("--library", default="pandas")
    parser.add_argument("--rules", type=Path, help="use hand-written rules instead of the LLM")
    parser.add_argument("--old-python", type=Path, default=OLD_PYTHON)
    parser.add_argument("--new-python", type=Path, default=NEW_PYTHON)
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args()

    repo = args.repo.resolve()
    state = MigrationState(
        repo_path=str(repo),
        changelog_path=str((args.changelog or repo / "CHANGELOG_pandas2.md").resolve()),
    )
    print("API Migration Agent")
    print(f"repo: {repo}")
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
        print("\nAdd a key to .env, or run without the LLM:")
        print("  python run.py --rules examples/pandas_rules_manual.json")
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
