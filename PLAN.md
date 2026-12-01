# Plan

Team: Abhinav R (Team Leader), Sharan Karthick V, Sarveshvar S

## Phases

| Phase | What | Status |
|---|---|---|
| 1 | Foundation: project structure, two venvs, demo repo, state models, LLM wrapper | Done |
| 2 | Changelog Analyst, Repo Scanner, Patcher (renames), Test Runner, Orchestrator, `run.py` | Done |
| 3 | LLM patches for complex rules, Fixer, patch/test/fix loop with rollback | Done |
| 4 | Reporter: `migration.diff`, `report.md`, `report.html`, summary table | Done |
| 5 | Streamlit UI with live pipeline, metrics and result tabs | Done |
| 6 | Demo safety: LLM backoff and fallback, answer cache, reset script, clear errors, unit tests | Done |
| 7 | Submission: README, AI usage log, deck | Done |
| Extra | Read-only viewer deployed on Snowflake | Done |

## Milestones

| When | Target | Status |
|---|---|---|
| 30 Nov, 3:00 PM | First judge review: Phases 1 and 2 | Done |
| 1 Dec, 11:00 AM | First Evaluation (20%): full loop works | Ready |
| 1 Dec, before 1:00 PM | Submit GitHub repo, README, deck (max 15 slides) | Ready |
| 1 Dec, afternoon | Final Evaluation (80%): 5 min talk + live demo, 5 min Q&A | Ready |

## Demo checklist

1. `python scripts/reset.py` for a clean state (keeps the LLM answer cache).
2. `.venv\Scripts\streamlit run ui/app.py`, then press **Run migration**.
3. If the network or LLM fails: tick **Use cached LLM responses**, or turn on
   **Offline rules**.
4. Expected result: tests 4/10 → 10/10, 5 rules, 5/5 call sites patched.
