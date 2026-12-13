# Plan 2026-12-02 — Incremental prediction verdicts

**Goal:** A weekly run that adds one article re-judges only the claims that need it, so the verdict pass takes minutes instead of a day.
**Why now:** `data/cron/weekly.log`: the predictions step took 8,692 s on 10-11 and 75,145–97,226 s on 11-15, 11-22 and 12-06. Those three weekly runs (each adding 1–2 articles) lasted 29–35 h. `_run_verdicts` re-judges **all** ~640 claims in 43 batches whenever the corpus fingerprint moves. At 12-06's ~37 min per batch, that is a day of the Mac mini.
**Roadmap items:** #65
**Category:** infra
**Source:** roadmap 2026-12
**Nights:** 1
**Escalation:** none
**Acceptance:**
- `.venv/bin/python -m pytest -q tests/test_predictions_incremental.py` passes
- `.venv/bin/python -m pytest -q` and `make lint` pass
- With a fake client, a run over a prior `predictions.json` where every claim already has a non-pending `llm_verdict` makes **zero** verdict calls; adding one article's claims makes calls only for those claims

## Goal

Make `analysis/predictions.py`'s verdict pass incremental and resilient. Judge new claims.
Re-judge `pending` ones on a slow cadence. Never re-judge settled ones. Split and retry a batch
that fails to parse instead of dropping all 15 claims.

## Context

- `run()` already **resumes extraction** per article (`done_slugs` from the prior
  `predictions.json`). Extraction is not the problem (31 min on 12-06). The verdict pass is:
  `_run_verdicts(client, all_predictions)` walks every prediction every run.
- `llm_verdict` is advisory. `adjudicate.effective_verdict` ranks
  `human_verdict > evidence_verdict > llm_verdict > status`. Whatever this change does, it must
  never drop or overwrite `human_verdict` / `evidence_verdict` (they live on the same records).
- `target_date_or_horizon` is free text ("within 5 years", "near-term"), so "the horizon has
  passed" cannot be computed reliably. Use time since last judgement instead.
- Plan 2026-12-01 adds `analysis/llm_batching.extract_json`. Use it if it has merged. If not,
  keep the current parse and note it.

## Steps

1. **Failing tests first**, `tests/test_predictions_incremental.py`, with a fake conductor
   client that records the claims it is asked to judge:
   - every claim already carries a non-`pending` `llm_verdict` → 0 calls;
   - claims without `llm_verdict` → judged;
   - `pending` claims whose `llm_verdict_at` is older than `REJUDGE_PENDING_DAYS` (default 28)
     → judged; younger → not;
   - a claim with `human_verdict` keeps it after the run, byte-for-byte;
   - a batch whose reply is garbage is split in half and retried, down to single claims. A
     single claim that still fails stays unjudged and is counted, not silently skipped.
2. **`_needs_verdict(p, today)`** (pure) and a selection step in `_run_verdicts` that batches
   only the selected claims. Stamp `llm_verdict_at` (ISO date) on every claim judged.
   Existing claims with an `llm_verdict` but no stamp are treated as judged today. That avoids
   a one-time full re-judge, which is the failure this plan removes.
3. **Split-and-retry** on parse failure, as tested. Log one INFO summary line:
   `verdicts: judged N, carried M, failed K`.
4. **`--rejudge-all`** flag (or a `rejudge_all=True` argument reachable from
   `python -m analysis.predictions`) for an owner who wants a full re-audit. Document it in
   the module docstring and `docs/architecture.md`'s predictions entry.
5. Verify: full suite, `make lint`. Clear `__pycache__` before trusting a red→green proof.
   Optionally run against a **copy** of `data/analysis/predictions.json` in a temp dir with
   the fake client to report the real carried/judged split. Do not overwrite the live file.

## Out of scope

The psychoprofile map cache (#68); per-call latency in the conductor (owner); changing verdict
semantics or the prompt beyond what 2026-12-01 does.
