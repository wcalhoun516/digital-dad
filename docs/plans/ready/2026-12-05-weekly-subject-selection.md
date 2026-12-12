# Plan 2026-12-05 — Weekly subject selection from strength

**Goal:** Pick this week's column subject by scoring current headlines against the positions index, and return "nothing this week" when no subject is strong enough.
**Why now:** The positions index shipped (#43, PR #123: 611 claims → 107 subjects with won/lost records) and the column's compose core shipped (PR #125). Selection (#44) is the missing link between them. `positions` is not in `analysis/__main__.py`'s `DERIVED_MODULES`, so the index goes stale as the weekly refresh grows predictions (642 claims on 12-07 vs the 611 it was built from).
**Roadmap items:** #44
**Category:** analysis
**Source:** roadmap 2026-12
**Nights:** 2
**Escalation:** none
**Acceptance:**
- `.venv/bin/python -m pytest -q tests/test_subject_selection.py tests/test_analysis_main.py tests/test_positions.py` passes
- `.venv/bin/python -m pytest -q` and `make lint` pass
- `make select-subject ARGS=--offline` (or the module's `--headlines FILE` mode) prints a ranked table, or `nothing this week`, from a fixture headlines file without network or conductor
- `analysis/subject_selection.py` is listed in `docs/architecture.md`

## Goal

`select(headlines, positions, *, embed, today) -> Selection | None`. `Selection` carries the
chosen subject, the matching headline, a score breakdown and an evidence-pack query for
`weekly_column.build_evidence_pack`. `None` means "nothing this week", and that is a normal,
tested outcome, not an error.

## Context

- `positions.json` subjects carry their claims, date span and won/lost tally (via
  `adjudicate.effective_verdict`). `positions._live_embed` embeds with the pinned
  `sbert-mpnet-v2` through the conductor (D2). Reuse it. Do not add an embedding model.
- Headlines: `on_this_day._fetch_headlines` already reads the configured RSS feeds. Reuse it
  behind an injectable seam. Do not add feeds, and keep feed choice out of new literals
  (roadmap #67 will move it to a subject profile).
- The spec's scoring idea (`docs/superpowers/specs/2026-09-07-next-phase-design.md`, Arc B):
  **match × depth × adjudicated coverage × recency**. Depth is the claim count, coverage is
  the share of claims adjudicated, and recency is how recently he wrote on it.

## Steps

1. **Night 1: positions joins the weekly refresh.** Failing test first in
   `tests/test_analysis_main.py`: `"positions"` is in `DERIVED_MODULES` with upstream
   `("predictions.json",)`, and `run_derived` rebuilds it when `predictions.json` changes.
   Then add it, with `_build_derived` calling `positions.run()`. Note in the PR: unlike the
   other derived builders, it embeds through the conductor, so it can fail when the conductor
   is down. `run_derived` already isolates that failure.
2. **Failing tests first**, `tests/test_subject_selection.py`, with a fake `embed` (fixed
   vectors) and fixture positions:
   - a headline close to a deep, well-adjudicated subject wins over one close to a thin
     subject;
   - every candidate below `MIN_SCORE` → `None`;
   - an empty headline list → `None`;
   - the score breakdown's four factors are present and multiply to the score;
   - ties break deterministically (by subject id).
3. **`analysis/subject_selection.py`** implementing `score`, `select`, and a CLI:
   `python -m analysis.subject_selection [--headlines FILE] [--json]` prints the top 5 with
   breakdowns, or `nothing this week`. Add a `select-subject` Make target. The threshold is a
   module constant with a comment explaining how it was chosen. If you can, calibrate it on
   the last few weeks' `on_this_day_*.html` headlines in `data/cron/emails/` (read-only) and
   report the hit rate in the PR body.
4. Docs: `docs/architecture.md` entry; mention the Make target in README's analysis section
   (`tests/test_docs_coverage.py` checks referenced targets exist).
5. Verify: full suite, `make lint`, `make dashboard`. Clear `__pycache__` before trusting a
   red→green proof.

## Out of scope

Composing, gating or sending the column (#46 is plan 2026-12-04; #45's runner and weekly-job
wiring come after, and the weekly job is `bin/`, owner); new RSS feeds.
