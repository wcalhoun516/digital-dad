# Plan 2026-12-03 — Accepted ingest items become corpus

**Goal:** Accepting a reviewed ingest item writes its documents to `data/raw/` and links them from the manifest, so analysis and training actually see them.
**Why now:** `ingest/review.py::accept_item` appends a manifest entry with **no `file` key** and writes no raw file. `analysis.utils.load_articles` skips entries without `file`, so every accepted item is invisible to analysis (found in PR #116). `training/prepare.py` counts it as `unreadable` (PR #120). The `.epub`, `.pdf` and `.eml` handlers (#92, #122) therefore have no payoff, and the owner's first book would disappear after review.
**Roadmap items:** #66
**Category:** ingest
**Source:** roadmap 2026-12
**Nights:** 2
**Escalation:** none
**Acceptance:**
- `.venv/bin/python -m pytest -q tests/test_ingest_review.py tests/test_ingest_accept_raw.py` passes
- `.venv/bin/python -m pytest -q` and `make lint` pass
- In a temp `DATA_DIR`, staging a two-chapter `.epub` fixture, accepting it and calling `load_articles()` returns two documents with the item's provenance; `training.prepare.training_exclusion` reports them trainable, not `unreadable`

## Goal

Implement the flow the ingest design already specifies
(`docs/superpowers/specs/2026-08-13-corpus-ingest-design.md` § *Flow* and § *One source
yields many documents*): `data/raw/<id>.json` + a manifest entry with provenance, one
**document** per unit of analysis, all sharing one `source_id`.

## Context

- Queue items carry `documents: [{"title", "text", "ordinal"}]` (`ingest/extract.py`) and
  `meta`. Review is per source (a book prompts once). Analysis is per document.
- Scraped raw files have the keys `url, title, date, body, tags, word_count, source, slug, …`
  and manifest entries `slug, title, date, url, tags, word_count, file` (+ `content_hash`,
  `provenance`). **Use only these existing keys.** If you find you need a new manifest key,
  stop: that is a corpus-manifest format change, so make the PR body's first line
  `ESCALATION: corpus manifest format`.
- `data/raw/` is gitignored (D7). Nothing ingested is committed. Never write the real
  `data/` from tests. Use the `tmp_path` / `DATA_DIR` fixtures the existing ingest tests use.
- `apply_decision` and the console's `POST /console/api/review` both reach `accept_item`, so
  fixing it fixes both surfaces.

## Steps

1. **Failing test first**, `tests/test_ingest_accept_raw.py`: accept a fixture item with two
   documents in a temp data dir. Assert two raw files exist with a non-empty `body`, two
   manifest entries each with `file` pointing at them, the same `provenance.source_id`, and
   distinct slugs (`<id>-01`, `<id>-02`, zero-padded by document count). Assert
   `load_articles()` returns both. It fails today.
2. **`accept_item`** writes one raw JSON per document (`body` = document text, `source` =
   `"ingest"`, `title` = document title, else `"<item title> — <ordinal>"`, plus the item date)
   and one manifest entry per document. Writes are non-clobbering: if a raw file with that slug
   already exists, refuse with a `ReviewError` and do not touch the manifest. Write raw files
   first and the manifest last, so a crash cannot leave entries pointing at nothing.
3. **Idempotence and dedupe:** accepting the same `content_hash` twice must not duplicate
   entries. Reuse `dedupe_manifest_entries` / the manifest-check rules (`make manifest-check`
   must stay clean on the temp corpus). Add a test.
4. **Training path test:** `training.prepare.training_exclusion` returns trainable for an
   accepted written document. Add a test asserting the `unreadable` count drops to 0 for it.
5. Update `docs/architecture.md`'s ingest section: accepted items now land in `data/raw/`.
   Remove the stale notes that call it a gap.
6. Verify: full suite, `make lint`, `make dashboard`. Clear `__pycache__` before trusting a
   red→green proof.

## Out of scope

Backfilling previously accepted items (there are none in the live manifest; check with
`make manifest-check` and say so in the PR); the `.docx` handler (#33); modality conditioning
(#41).
