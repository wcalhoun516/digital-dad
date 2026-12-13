# Changelog

Record of notable shipped changes. **The agent may only add a new entry; humans curate
existing entries.** The daily product-dev agent adds one dated entry for its own shipped work
and never edits or removes existing ones. Newest on top.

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
