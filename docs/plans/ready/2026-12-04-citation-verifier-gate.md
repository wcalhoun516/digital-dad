# Plan 2026-12-04 — Citation verifier: the weekly column's publish gate

**Goal:** Add a pure, offline gate that rejects any composed column whose citations, quotes or paragraphs are not grounded in the evidence pack, so the weekly column can never render an unverified claim.
**Why now:** PR #125 shipped the column's compose/render core (`analysis/weekly_column.py`). Its docstring says there is "deliberately no CLI or runner yet" because "until the gate exists there is nothing to enforce that with". #46 is the only thing blocking the column (#45), which is the family-facing payoff of the positions work (#43, PR #123). Goal 1: evidenced, not hallucinated.
**Roadmap items:** #46
**Category:** analysis
**Source:** roadmap 2026-12
**Nights:** 2
**Escalation:** none
**Acceptance:**
- `.venv/bin/python -m pytest -q tests/test_citation_gate.py tests/test_weekly_column.py` passes
- `.venv/bin/python -m pytest -q` and `make lint` pass
- `analysis/citation_gate.py` is listed in `docs/architecture.md` (`tests/test_docs_coverage.py` enforces it)
- A mutation pass over the gate's checks is reported in the PR body (each check removed → at least one test fails)

## Goal

`verify(column, pack, *, article_text) -> GateResult` where `GateResult` has `ok: bool` and
`errors: list[str]` (human-readable, suitable as `compose(..., feedback=errors)` input). It
**fails closed**: any doubt is an error.

## Context

- `parse_column` returns `{"title", "paragraphs", "markers"}` with grouped markers already
  normalized to `[1][3]`. `build_evidence_pack` numbers sources `[1..n]`, one per article,
  keyed by slug. `compose` accepts `feedback=` (the gate's errors) for a retry. `render_html`
  already refuses unresolved markers; the gate is the full check.
- **The corpus has glued words** (memory note and PR #125's run: `caseagainstan`). Raw bodies
  lost spaces where markup was stripped. Quote matching must **drop all whitespace** on both
  sides (and normalize curly quotes, dashes and NFKC) before searching. Collapsing whitespace is
  not enough. PR #125 measured 7/7 real quotes verbatim only once whitespace was ignored.
- Article text comes in through an injected `article_text(slug) -> str` seam, so tests are
  offline and the real caller uses the raw corpus. Do not read `data/raw` in tests.

## Steps

1. **Failing tests first**, `tests/test_citation_gate.py`, one per rule:
   - a marker `[n]` with no source in the pack → error naming `n`;
   - a paragraph with no marker → error naming the paragraph index (the title is exempt);
   - a quoted span (straight or curly double quotes, at least 4 words) that is not in the
     cited article's text after normalization → error quoting the span;
   - a quoted span that **is** present only modulo glued words (`"the case against an"` vs
     body `caseagainstan`) → passes;
   - a quote whose paragraph cites two sources passes if it appears in **either**, and fails
     if it appears only in an uncited source;
   - a source in the pack that the column never cites is **not** an error (warn only);
   - an empty column → error.
2. **`analysis/citation_gate.py`** (pure, stdlib only) implementing the above. Keep the
   normalizer a small public function (`normalize_for_match`) with its own tests. Rule 3 will
   reuse it elsewhere.
3. **Wire it, without a runner:** add `compose_verified(pack, *, generate, article_text,
   max_attempts=3, author=...)` in `weekly_column.py`. It loops compose → verify, feeding
   errors back, and returns the verified column or raises `UnverifiedColumn` with the last
   errors. Test it with a fake `generate` that is wrong once and right the second time, and one
   that is always wrong.
4. Update the module docstring's pipeline diagram (`[verify — #46]` → `verify`) and
   `docs/architecture.md`.
5. Verify: full suite, `make lint`, mutation pass on the gate's rules. Clear `__pycache__`
   before trusting a red→green proof.

## Out of scope

The runner, CLI, Gmail draft and weekly-job wiring (#45; the weekly job is `bin/`, owner);
subject selection (#44, plan 2026-12-05).
