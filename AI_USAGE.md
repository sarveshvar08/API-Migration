# AI usage log

| Time | Tool | What it did | What we checked or fixed |
|---|---|---|---|
| 2026-11-30 12:55 | Claude Code (Claude Sonnet 5.5) | Phase 1 setup: project structure, two Python 3.11 environments, demo repo with tests and changelog, state models, LLM wrapper, docs | Demo tests: 10 passed on pandas 1.5.3; 6 failed, 4 passed on pandas 2.2.3. A hand-migrated copy passed 10/10 on 2.2.3. LLM retry and fallback checked with fake providers. No live LLM call yet (no key set). Team review: pending. |
