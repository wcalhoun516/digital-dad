# Plan 2026-12-01 — Context-safe local-LLM batches

**Goal:** Make the psychoprofile map and prediction calls return parseable JSON from the local T2 model by budgeting prompt size, putting the instructions after the material, and parsing replies tolerantly.
**Why now:** `data/cron/weekly.log`, 12-06 run: psychoprofile logged "batch N response not valid JSON, stored as raw text" for **37 of 38** map batches. The predictions verdict pass logged ~22 such batches out of 43. Every weekly run since 2026-06-14 has logged 58–62 of these warnings. The stored per-batch "analyses" in `data/analysis/psychoprofile.json` read "Based on the text provided, here is a summary…". The model is summarizing articles, not following the instructions, so the Psychoprofile tab is built on generic summaries (goal 3).
**Roadmap items:** #64
**Category:** infra
**Source:** roadmap 2026-12
**Nights:** 2
**Escalation:** none
**Acceptance:**
- `.venv/bin/python -m pytest -q tests/test_llm_batching.py tests/test_psychoprofile_batches.py tests/test_predictions_call_guard.py` passes
- `.venv/bin/python -m pytest -q` and `make lint` pass
- A one-batch live probe (step 1) is recorded in the PR body: the prompt's token estimate, whether the reply parsed before the change, and whether it parses after

## Goal

The weekly refresh's LLM-backed outputs (psychoprofile, prediction verdicts) should be built from
replies the code can actually parse. A reply that cannot be parsed must leave a diagnosable
trace, not silently vanish (verdicts) or be stored as an "analysis" (psychoprofile).

## Context

- `analysis/psychoprofile.py`: `MAP_PROMPT` puts the instructions **first** and `{articles}`
  **last**. `_batch_articles` packs a fixed 5 articles per batch (~15k tokens at a median of
  ~3k tokens per article). `run()` keeps everything between the first `[` and the last `]`.
  When that fails, it appends `{"raw": text, "batch": i}` to `per_article_analyses` and the
  reduce phase consumes it as though it were analysis.
- `analysis/predictions.py`: `VERDICT_PROMPT` has the same layout with 15 claims per batch.
  `_run_verdicts` uses the same `[`…`]` slice, logs a warning on failure, and **discards the
  reply**, so nobody can tell why it failed.
- The conductor (`local-llm-conductor/config/models.yaml`, read-only for you) sets no
  `num_ctx` for `gemma4:12b-it-qat` / `gemma4:e4b`. Ollama's default window is far below 15k
  tokens and drops the **oldest** tokens, which are exactly the instructions.
  **Hypothesis A:** the map prompts overflow the window and the instructions are lost.
  **Hypothesis B (verdicts):** the verdict prompts are short (~1.5k tokens), so their failures
  are more likely output-side: the reply hits `max_tokens=4096` (`finish_reason == "length"`)
  or arrives in a code fence or after a preamble.
- The conductor contract is `docs/conductor-contract.md`. All calls go through it (D1). No API
  keys.

## Steps

1. **Confirm or refute A and B (night 1, first).** Use a test plus a one-off probe whose
   results go in the PR body. Add no new files under `scripts/`.
   - Failing test first, `tests/test_psychoprofile_batches.py::test_batches_fit_budget`: with
     fake articles of known length, every batch's estimated prompt tokens (use the repo's
     existing chars/4-style estimate if there is one, otherwise `len(text)//4`) stays ≤ a
     module-level `PROMPT_TOKEN_BUDGET`. It fails today, because 5 long articles exceed any
     sane budget.
   - Live probe (conductor up, T2, one batch, no file writes): send one real map batch as-is
     and once with the instructions restated after the material. Record the reply's first
     120 chars, `finish_reason` and parse result for each. If the conductor is down, say so in
     the PR body and rely on the tests.
2. **`analysis/llm_batching.py` (new, pure).** `estimate_tokens(text)`,
   `pack(items, budget, size_of)` (greedy, keeps order, never splits an item, and puts an
   oversize item alone in its own batch with a warning) and `extract_json(text, kind="array"|"object")`.
   `extract_json` strips code fences, skips preamble, and for arrays salvages the complete
   elements before a cut-off tail. It returns `None` rather than raising. Tests in
   `tests/test_llm_batching.py` cover fenced, preambled, cut-off and garbage replies. Add the
   module to `docs/architecture.md` (`tests/test_docs_coverage.py` enforces it).
3. **Psychoprofile.** Batch with `pack` under `PROMPT_TOKEN_BUDGET` (start at 6,000 tokens and
   say why in a comment). Restate the task and the JSON schema in a short block **after** the
   articles. Parse with `extract_json`. An unparsed batch is retried once at half size. If it
   still fails, it goes to a separate `failed_batches` list (slugs + reply head/tail), **never**
   into `per_article_analyses`, and the reduce phase only sees parsed analyses. Log a summary:
   `parsed X/Y batches`.
4. **Predictions (night 2).** Same layout change for `VERDICT_PROMPT` and the extraction
   prompt. Parse with `extract_json`. On failure, log `finish_reason` and the reply's first and
   last 120 chars at WARNING. Keep the behaviour otherwise; plan 2026-12-02 makes verdicts
   incremental and adds split-and-retry. Extend `tests/test_predictions_call_guard.py` (or a
   new `tests/test_predictions_parse.py`) with a fenced reply and a preambled reply that both
   now yield verdicts.
5. **Seam, not a rewrite.** While you are in those prompts, do not add new references to the
   subject by name. Leave a `# subject: see roadmap #67` comment where the name is
   interpolated.
6. Verify: full suite, `make lint`, `make dashboard`. Clear `__pycache__` before trusting a
   red→green proof (external volume).

## Out of scope

Changing conductor config (owner, sibling repo); caching map batches (#68); re-running the
full weekly analysis (the weekly job does that).
