# AI usage log

Team: Abhinav R (Team Leader), Sharan Karthick V, Sarveshvar S

## AI tools

| Tool | Where | Role |
|---|---|---|
| Claude Code (Claude Sonnet 5.5, Claude Opus 5.5) | Development | Helped write the code, tests, docs and deck, and diagnose problems |
| Google Gemini API (`gemini-3.8-flash`) | Inside the agent | Primary LLM: changelog rules, complex patches, fixes, report summary |
| Groq API (`openai/gpt-oss-120b`) | Inside the agent | Fallback LLM when Gemini fails |

## What AI helped with, and what we checked or fixed

| When | Phase | What AI helped with | What we checked or fixed |
|---|---|---|---|
| 30 Nov, 12:55 | 1. Foundation | Claude Code (Sonnet 5.5): project structure, two Python 3.11 environments, demo repo with tests and changelog, state models, LLM wrapper | Demo tests pass 10/10 on pandas 1.5.3 and fail (4 pass, 6 fail) on 2.2.3. A hand-migrated copy passed 10/10 on 2.2.3. LLM retry and fallback checked with fake providers. |
| 30 Nov, 15:06 | 2. Core agents | Claude Code (Sonnet 5.5): Changelog Analyst, Repo Scanner, Patcher, Test Runner, Orchestrator, `run.py`, hand-written rules file | With hand-written rules, tests went from 4/10 to 7/10 (renames applied, complex rules pending). Edge cases checked: comments, CRLF, unicode, `list.append` ignored. Replaced `Patch.applied` with `Patch.status`. |
| 30 Nov, 15:14 | 3. Fix loop | Claude Code (Sonnet 5.5): LLM patches for complex rules, strict test runs with JUnit XML, Fixer, patch/test/fix loop with rollback, run log | Fake-LLM simulations: fix on attempt 1, rollback after 3 attempts, repeated-fix stop, no-LLM handling, failing-baseline stop. **Fixed:** baseline failures were labelled `migration`; failures were reassigned to an unrelated file. |
| 30 Nov, 16:11 | 4. Reporter | Claude Code (Sonnet 5.5): `migration.diff`, `report.md`, `report.html`, summary table | Report figures match the run state; an LLM summary containing digits is rejected; HTML is escaped. **Fixed:** a syntax error introduced in `run.py`. |
| 30 Nov, 16:21 | First live run | Gemini and Groq (runtime): 5 rules extracted, 3 complex call sites patched, summary written. Claude Code reviewed the diff | 10/10 tests on pandas 2.2.3, no Fixer attempts. Gemini returned 503 (high demand) and Groq answered, so the fallback worked. |
| 30 Nov, 18:05 | 5. Web UI | Claude Code (Opus 5.5): Streamlit UI (`ui/app.py`) with live pipeline, metrics, tabs, offline-rules switch and last-good snapshot | Tested end to end in the browser: a run from the button went 4/10 → 10/10 in 12.9 s. In one run the LLM's `pd.concat` rewrite of `orders.py:17` left 9/10; the Fixer repaired it on attempt 1 (10/10). No agent code changed. |
| 1 Dec, 10:45 | 6. Demo safety | Claude Code (Opus 5.5): LLM backoff and Gemini → Groq fallback, `--use-cache` and UI checkbox, `scripts/reset.py`, clear error stops, 25 unit tests | 25/25 unit tests pass. Each error case (no tests, baseline failing, syntax-error patch, timeout, missing key) run through `run.py`. 3 clean LLM runs: all 4/10 → 10/10, 5/5 patched, 0 retries. Offline cache rerun with no API key: 10/10, 0 requests. **Fixed:** the Analyst invented `DataFrame.mean_absolute_deviation` for the `mad` rule in every run; the prompt now keeps the changelog's expression. |
| 1 Dec, 11:00 | 7. Submission | Claude Code (Opus 5.5): README, this log, presentation deck (14 slides) | Every number in the README and deck comes from real runs (`outputs/migration_state.json`, run logs). Checked `.env` and virtual environments are not in git before pushing. |

| 1 Dec, 10:55 | Snowflake viewer | Claude Code: read-only viewer (`snowflake/`) that bundles a finished run into one pasteable Streamlit file. Claude in Chrome: deployed it to Snowsight as `MIGRATION_DEMO.PUBLIC.API_MIGRATION_AGENT_V2` | Viewer tested locally with Streamlit's AppTest (no errors). Before pasting, the bundled data was searched for local paths and API-key patterns: none found. The team signed in to Snowflake themselves and approved the app name, location, compute pool and warehouse; nothing new was created. On the deployed app: 4/10 → 10/10, 5 rules, 5/5 call sites, all 5 tabs load, no errors. |
| 1 Dec, 11:35 | Custom input | Claude Code (Opus 5.5): repo and changelog input boxes in the UI with path checks and a "Reset to the demo" button; a sample custom repo (`custom_test`, kept outside this repo) | The agent was run on the unseen custom repo (4 different removed pandas APIs): 0/4 → 4/4 tests, 4/4 call sites, from the command line and from the UI button. Tested with Streamlit's AppTest: default paths, a missing folder (error shown, Run disabled), a custom run, Reset to the demo. No exceptions. |

## Notes

- The team is responsible for all AI-written code; each phase was run and
  tested before it was committed.
- API keys live only in `.env`, which is git-ignored and was never committed.
- `demo_repo/CHANGELOG_pandas2.md` is a short summary of the pandas 2.0 release
  notes in our own words, written with AI assistance. It is not the official
  release notes text.
