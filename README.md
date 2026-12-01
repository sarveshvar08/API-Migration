# API Migration Agent

Hackathon theme: AI for Creators. Problem Statement 3: API Migration Agent.

**Team:** Abhinav R (Team Leader), Sharan Karthick V, Sarveshvar S

**Status:** Phase 5. The Changelog Analyst, Repo Scanner, Patcher, Test Runner,
Fixer, Reporter and Orchestrator are built, and the Streamlit UI (`ui/app.py`)
runs them live. Each run writes `outputs/report.md`, `outputs/report.html` and
`outputs/migration.diff`.

The loop is patch, test, fix, test: at most 3 attempts per file, an early stop on
a repeated fix, and per-file rollback. Every step is logged to
`outputs/run_log.jsonl`. LLM-written code is executed by the tests, so run the
agent only on repositories and changelogs you trust.

## Run

```powershell
python run.py                                              # needs a key in .env
python run.py --rules examples/pandas_rules_manual.json    # hand-written rules, no LLM
```

Results are written to `outputs/`. The original repo is never modified.

**Scanner limit:** there is no type inference, so method rules are matched by
name in files that import the library.

## UI

```powershell
.venv\Scripts\streamlit run ui/app.py
```

Opens at http://localhost:8501. **Run migration** starts `run.py` in a
subprocess with the `.venv` Python (each run patches a fresh copy of
`demo_repo`). The page shows:

- metric cards: tests before → after, rules (rename / complex), call sites
  patched (code / LLM / Fixer), run time, LLM requests
- the agent pipeline, live, read from `outputs/run_log.jsonl` once a second
- tabs: Rules, Call sites, Diff, Tests (per-test before/after from `outputs/junit/`), Report

The UI changes no agent logic; it only starts `run.py` and reads `outputs/`.
After each completed run it keeps a copy in `outputs/_last_good/`, so if a run
fails (for example the LLM is down) the last good results stay on screen. The
**Offline rules** switch runs with `examples/pandas_rules_manual.json` instead
of asking the LLM to read the changelog.

## Problem

When a library ships breaking changes, developers read the changelog, search the
codebase, rewrite each call and re-run tests by hand. It is slow, and calls are
easy to miss.

## Solution

A multi-agent system that reads a changelog, finds affected code, patches it and
uses the test suite as the verification gate.

| Component | Job |
|---|---|
| Orchestrator | Runs the agents in order and manages the retry loop |
| Changelog Analyst | Turns changelog text into structured rules |
| Repo Scanner | Finds affected call sites with `ast` |
| Patcher | Applies renames with plain code, uses the LLM for complex changes |
| Test Runner | Runs pytest and collects results |
| Fixer | Repairs failing files, at most 3 attempts, rolls back per file |
| Reporter | Summarises changes, results and items needing a human |

The agent is meant to be generic. The demo case is pandas 1.5.3 to 2.2.3.

## Setup (Windows, Python 3.11)

```powershell
uv venv .venv-old --python 3.11 --seed
uv pip install --python .venv-old\Scripts\python.exe -r requirements-old.txt
uv venv .venv --python 3.11 --seed
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
Copy-Item .env.example .env   # then add your own keys
```

## Show the problem

```powershell
.venv-old\Scripts\python.exe -m pytest demo_repo   # passes
.venv\Scripts\python.exe -m pytest demo_repo       # fails
```

## AI tools used

- Claude Code (Claude Sonnet 5.5): development assistance, logged in [AI_USAGE.md](AI_USAGE.md)
- Google Gemini API (`gemini-3.8-flash`): primary LLM at runtime
- Groq API (`openai/gpt-oss-120b`): fallback LLM at runtime

## APIs, libraries and datasets

- **APIs:** Google Gemini API, Groq API
- **Libraries:** pandas, numpy, pytest, pydantic, google-genai, groq,
  python-dotenv; Python standard library (`ast`)
- **Tools:** uv, Git
- **Datasets:** no external datasets. `demo_repo/`, its test data and
  `CHANGELOG_pandas2.md` were written for this hackathon with AI assistance.
  The changelog is a short summary in our own words, not the official pandas
  release notes.
