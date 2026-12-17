# Changelog

Record of notable shipped changes. **The agent may only add a new entry; humans curate
existing entries.** The daily product-dev agent adds one dated entry for its own shipped work
and never edits or removes existing ones. Newest on top.

## 2026-12-17

- **Accepted ingest items become corpus** (roadmap #66, plan 2026-12-03). Accepting a reviewed
  item now writes one `data/raw/<slug>.json` per document and one manifest entry per document
  naming it, all sharing the item's `source_id`. `load_articles()` and `training.prepare`
  therefore see accepted books, letters and mail for the first time. Before this,
  `training.prepare` counted them `unreadable` and analysis never saw them. Writes never
  overwrite, the manifest is replaced atomically, and a failed or interrupted accept can be
  retried without duplicates. The fresh review led to three more fixes: reviewer dates must
  be ISO, `psychoprofile --remote` now refuses private documents, and orphan raw files from a
  killed process are adopted rather than blocking the item.

## 2026-12-14

- **Context-safe local-LLM batches** (roadmap #64, plan 2026-12-01). A live probe showed why
  the Psychoprofile map replies were prose. A 5-article batch (~12.5k estimated tokens) was
  served by the T2 fallback `gemma4:e4b`, which kept only its last ~2,048 tokens, and the
  instructions sat at the start. Map batches are now packed under a 3,000-token budget (one
  article per batch on this corpus, long articles trimmed), with the task restated after the
  material. Replies are parsed tolerantly (`analysis/llm_batching.py`), and unparsed batches
  are retried at half size, then recorded in `failed_batches` instead of being passed to the
  reduce phase as "analysis". Prediction extraction and verdict prompts use the same layout
  and parser. An unparsed reply now logs its `finish_reason` and head/tail instead of being
  silently dropped.

## 2026-12-13

- **`.docx` ingest handler** (roadmap #33): Word documents dropped in `data/inbox/` or uploaded
  through the console now stage into the review queue. Stdlib only, no new dependency.
  Tracked changes resolve as accepted, field codes and duplicated text boxes are skipped,
  and password-protected or legacy `.doc` files are refused rather than read.

## 2026-05-29

- Added `docs/` (architecture, goals, decisions, roadmap, daily-log) and root `CLAUDE.md` as
  durable session context.
- Stood up the **daily product-dev agent**: `scripts/daily_routine_prompt.md` playbook +
  launchd job `com.calhoun.digitaldad-daily` (01:00 daily, opus-4.8/high) producing one
  reviewable draft PR per day. Never merges, never pushes to `main`.

## Earlier

- Initial project: complete scraper, analysis, dashboard, and training pipeline.
- Shipped Ask Dad (RAG chat), Track Record (predictions audit), and On This Day (weekly email).
