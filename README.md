# API Migration Agent

NextGen AI Hackathon · Theme: AI for Creators · Problem Statement 3: API Migration Agent

**Team:** Abhinav R (Team Leader), Sharan Karthick V, Sarveshvar S

An agent that reads a library's changelog, finds the code in a Python repo that
uses removed or changed APIs, patches it, and uses the repo's own test suite to
prove the patch works. It is library-agnostic; the demo migrates a small
package from **pandas 1.5.3 to pandas 2.2.3**.

## Problem

When a library ships breaking API changes, developers fix their code by hand:
they read the changelog, search the codebase for every affected call, rewrite
each one, then re-run the tests and repeat until they pass. It is slow, and a
single missed call becomes a bug in production.

## Solution

Six agents and an orchestrator. Plain code does everything it can (finding call
sites with `ast`, simple renames, running tests); the LLM is used only where
understanding is needed, and every LLM answer is checked: rules against a
schema, patches by the test suite.

```mermaid
flowchart LR
    CL[CHANGELOG.md] --> A[Changelog Analyst]
    A -- rules --> S[Repo Scanner]
    R[repo/] --> S
    S -- call sites --> P[Patcher]
    P -- patched copy --> T[Test Runner]
    T -- tests fail --> F[Fixer]
    F -- repaired file --> T
    T -- all pass, or 3 attempts used --> RP[Reporter]
    RP --> OUT[migration.diff<br/>report.md / report.html]
    O{{Orchestrator}} -.->|runs and logs every step| T
```

The loop is **patch → test → fix → test**: at most 3 Fixer attempts per file, an
early stop if the same fix comes back twice, and a per-file rollback, so a file
that can't be fixed is restored and flagged for a human. The original repo is
never modified; every run patches a fresh copy.

## Agents

| Agent | Job | Uses LLM |
|---|---|---|
| Orchestrator | Runs the agents in order, owns the retry loop (max 3), logs every step to `outputs/run_log.jsonl` | No |
| Changelog Analyst | Turns changelog text into structured rules (`rename` or `complex`), validated with pydantic | Yes |
| Repo Scanner | Finds the exact position of every affected call with `ast`; ignores look-alikes such as `list.append` | No |
| Patcher | Replaces exact text spans: renames by plain code, complex rewrites by the LLM; keeps comments and formatting | Yes (complex rules only) |
| Test Runner | Runs pytest on the old and new library versions, reads per-test results from JUnit XML | No |
| Fixer | Reads the traceback of a failing test and repairs the patched lines, at most 3 attempts per file | Yes |
| Reporter | Writes the diff and a Markdown/HTML report; every number comes from the run state, the LLM writes only a 3-line summary | Yes (summary only) |

## How to run

### Setup (Windows, Python 3.11, [uv](https://docs.astral.sh/uv/))

```powershell
uv venv .venv-old --python 3.11 --seed
uv pip install --python .venv-old\Scripts\python.exe -r requirements-old.txt   # pandas 1.5.3
uv venv .venv --python 3.11 --seed
uv pip install --python .venv\Scripts\python.exe -r requirements.txt           # pandas 2.2.3 + agent
Copy-Item .env.example .env   # then add GEMINI_API_KEY and/or GROQ_API_KEY
```

| venv | pandas | purpose |
|---|---|---|
| `.venv-old` | 1.5.3 | proves the demo repo works before migration (baseline) |
| `.venv` | 2.2.3 | runs the agent; the demo repo fails here until migrated |

### Command line

```powershell
python run.py                                              # full run, LLM reads the changelog
python run.py --rules examples/pandas_rules_manual.json    # hand-written rules, no changelog LLM call
python run.py --use-cache                                  # reuse saved LLM answers (works offline)
python scripts/reset.py                                    # clean state for a fresh demo
```

`run.py` prints each step, then a summary table. Results go to `outputs/`:
`migration.diff`, `report.md`, `report.html`, `migration_state.json`,
`run_log.jsonl`, `rules.json`, `call_sites.json`, `junit/` and the patched copy
in `work_repo/`.

### Web UI

```powershell
.venv\Scripts\streamlit run ui/app.py
```

Opens at http://localhost:8501. **Run migration** starts `run.py` and the page
shows, live: metric cards (tests before → after, rules, call sites patched,
run time, LLM requests), the agent pipeline step by step, and tabs for Rules,
Call sites, a coloured Diff, per-test before/after results and the Report.
The **Input: repo and changelog** panel takes the path of any repo and
changelog to migrate (default: the demo). Paths are checked before a run, and
**Reset to the demo** puts the defaults back. A custom repo must use pandas,
and its tests must pass on pandas 1.5.3; the repo itself is never edited.
Two switches make the demo safe: **Offline rules** (hand-written rules) and
**Use cached LLM responses** (a banner says so whenever it is on). If a run
fails, the last good results stay on screen.

### Snowflake viewer

A read-only viewer of the last completed run is deployed as a Streamlit in
Snowflake app (`MIGRATION_DEMO.PUBLIC.API_MIGRATION_AGENT_V2`):
**[open the Snowflake viewer](https://app.snowflake.com/ap-southeast-7.aws/oe37535/#/streamlit-apps/MIGRATION_DEMO.PUBLIC.API_MIGRATION_AGENT_V2)**
(needs a Snowflake login with access to the app). It shows the
same metrics and tabs as the local UI. The full agent cannot run inside
Snowflake (it needs two local Python environments, pytest and outside LLM
APIs), so the viewer shows a recorded run:

```powershell
.venv\Scripts\python snowflake\build_viewer.py   # bundle outputs/ into snowflake/streamlit_app.py
```

`streamlit_app.py` is one line of Python with the code and run data
compressed inside, so it can be pasted into the Snowsight editor. It needs
only streamlit: no files, packages or API keys.

### Unit tests

```powershell
.venv\Scripts\python -m pytest
```

25 tests for the scanner, patcher and LLM wrapper; no network needed.

## Demo results

Last run: 1 December 2026, `python run.py` with the live LLM, from a clean state.

| Measure | Result |
|---|---|
| Rules found by the Changelog Analyst | 5 (2 rename, 3 complex) |
| Call sites found | 5 of 5 expected, 0 false positives (`list.append`, `dict.items` decoys ignored) |
| Call sites patched | 5/5: 2 by plain code, 3 by the LLM |
| Tests on pandas 1.5.3 (baseline) | 10 passed, 0 failed |
| Tests on pandas 2.2.3, before | 4 passed, 6 failed |
| Tests on pandas 2.2.3, after | **10 passed, 0 failed** |
| Fixer retry rounds | 0 (every patch passed first time) |
| LLM requests | 5 |
| Run time | 10.0 s |

| Rule | Old API | New API | Type |
|---|---|---|---|
| R1 | `DataFrame.append` | `pandas.concat` | complex |
| R2 | `DataFrame.iteritems` | `DataFrame.items` | rename |
| R3 | `Index.is_monotonic` | `Index.is_monotonic_increasing` | rename |
| R4 | `pandas.Int64Index` | `pandas.Index` | complex |
| R5 | `DataFrame.mad` | `(df - df.mean()).abs().mean()` | complex |

**Stability:** three more full LLM runs from a clean state gave the same
result each time (4/10 → 10/10, 5/5 patched, 0 retries; 19.1 s, 36.9 s and
31.5 s). With the answer cache filled, a rerun with no API key and no network
also reached 10/10 in 2.5 s with 0 LLM requests.

**The Fixer in action:** in an earlier run from the UI (30 November), the LLM's
first rewrite of `orders.py:17` (`DataFrame.append` → `pd.concat`) left one test
failing (9/10). The Fixer repaired it on attempt 1 of 3, and the tests went to
10/10.

## Demo safety

- **LLM retries:** rate limits and overloads (429, 503) are retried with backoff
  (1 s, then 3 s). If Gemini still fails, the call falls back to Groq, and Gemini
  is skipped for the rest of that run.
- **Answer cache:** `--use-cache` saves each valid LLM answer in `outputs/.cache`,
  keyed by a SHA-256 hash of the prompt, so a demo can rerun without network.
- **Reset:** `python scripts/reset.py` deletes everything the agent generated and
  checks that `demo_repo` still matches git. Add `--clear-cache` to drop the cache.
- **Clear stops:** no tests found, tests already failing on the old version, a
  patch with a syntax error (rejected, original code kept), a pytest timeout
  (`--timeout SECONDS`) and a missing API key each end with a message that says
  what to do.

LLM-written code is executed by the tests, so run the agent only on
repositories and changelogs you trust.

## AI tools used

- **Claude Code** (Claude Sonnet 5.5 and Claude Opus 5.5): helped build the
  project. Every use, and what we checked, is logged in [AI_USAGE.md](AI_USAGE.md).
- **Google Gemini API** (`gemini-3.8-flash`): the primary LLM inside the agent
  (Changelog Analyst, Patcher, Fixer, Reporter summary).
- **Groq API** (`openai/gpt-oss-120b`): the fallback LLM inside the agent.

## Libraries, APIs and data sources

- **Libraries:** pandas, pytest, `ast` (Python standard library), pydantic,
  streamlit, google-genai, groq, python-dotenv
- **APIs:** Google Gemini API, Groq API
- **Data sources:** the pandas 2.0 release notes ("What's new in 2.0.0",
  https://pandas.pydata.org/docs/whatsnew/v2.0.0.html), which list the removed
  APIs used in the demo. `demo_repo/CHANGELOG_pandas2.md` is a short summary of
  those changes in our own words, and `demo_repo/` itself (a small sales-report
  package and its tests) was written for this hackathon with AI assistance.
  No external datasets.
- **Tools:** uv, Git, Snowflake (Streamlit in Snowflake, for the viewer)

## Known limits and next steps

**Limits**

- Dynamic access such as `getattr(df, name)` or `eval` is not detected.
- No type inference: method rules are matched by name, only in files that
  import the library, so an unrelated object with the same method name could be
  flagged.
- Python only, and the repo needs a pytest suite: the tests are the proof.
- LLM-written patches run inside the test suite, so the agent should only be
  used on trusted code.

**Next steps**

- Type inference to cut false matches.
- More library upgrades beyond pandas (the agent is already library-agnostic).
- Open a pull request with the patch, and run as a CI job when a dependency
  is bumped.

## Project layout

```
agents/        the six agents and the orchestrator
core/llm.py    LLM wrapper: Gemini, Groq fallback, retries, answer cache
core/state.py  pydantic models shared by all agents
demo_repo/     sales_report package, its tests and CHANGELOG_pandas2.md
examples/      hand-written rules for the offline mode
scripts/       reset.py
snowflake/     read-only viewer for Streamlit in Snowflake
tests/         unit tests for the agent
ui/app.py      Streamlit UI
run.py         command-line entry point
```
