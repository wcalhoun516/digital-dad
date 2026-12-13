# Roadmap

Rewritten monthly by the roadmap job (PR "roadmap: 2026-12"); the daily builder never edits it; the owner may edit it any time.

Legend: **P1** = do soon / high leverage · **P2** = valuable · **P3** = nice-to-have.
Size: **S** ≤ ~½ day · **M** ~1–2 days · **L** multi-day.
Categories (the builder rotates least-recently-worked first):
`infra · scraper · analysis · ingest · dashboard · training · family · docs`.

> Markers the builder reads: `*(in progress: <branch>)*` and `*(done <date>)*`. Item numbers
> are stable: never renumber or reuse a `#N`. Shipped work lives in `docs/changelog.md`,
> `docs/plans/done/` and the run history, not here.

---

## Planned execution order (2026-12)

The builder takes `plans/ready/` oldest filename first, one small PR per night.

| Order | Plan | Items | Why this, why now |
|-------|------|-------|-------------------|
| 1 | `plans/ready/2026-12-01-context-safe-llm-batches.md` | #64 | Since June, every weekly run logs ~60 "response not valid JSON" batches. The psychoprofile map step parsed **1 of 38** batches on 12-06. Its stored "analyses" are generic summaries ("Based on the text provided…"), so the profile tab is not about him (goal 3). |
| 2 | `plans/ready/2026-12-02-incremental-prediction-verdicts.md` | #65 | A week that adds one article re-judges all 642 claims. The verdict pass took **2.3 h on 10-11** and **26.6 h on 12-06**. Weekly runs with new articles now last 29–35 h (11-15, 11-22, 12-06). |
| 3 | `plans/ready/2026-12-03-ingest-accept-writes-raw.md` | #66 | `ingest.review.accept_item` writes no `data/raw/<id>.json`, so an accepted book, PDF or letter never reaches analysis or training. The whole ingest arc (#35, #34, #32) pays nothing until this lands. |
| 4 | `plans/ready/2026-12-04-citation-verifier-gate.md` | #46 | The weekly column's compose/render core merged in #125. It has deliberately no runner until the fail-closed gate exists. |
| 5 | `plans/ready/2026-12-05-weekly-subject-selection.md` | #44 | The positions index merged in #123. Choosing a subject from this week's headlines, including "nothing this week", is the next step of the column. |

**Plans 1 and 2 come first because they decide whether the archive is alive.** The weekly job
is "ok" on the liveness board, but 3 of its last 6 runs took more than a day and its LLM-backed
outputs are mostly unparsed. Plans 3–5 extend the product once the refresh is trustworthy
again.

---

## Shipped — do not rebuild

Ask Dad (RAG chat), Track Record (+ verdict backfill, calibration, adjudication CLI), On This
Day (+ auto-send, roundup), year-in-review, anthology, reading room, entity graph, intellectual
arc, Calhoun-isms, contradictions, entity stance, positions index (#43), corpus composition
panel, operator console (plan 0011, ADR D21) with upload, review, jobs and the eval
scoreboard, the ingest registry (`.txt`/`.md`, `.eml`/`.mbox`, `.epub`, `.pdf`), modality-aware
training data, the DAPT dataset (`make dapt-prep`), retrain-on-growth (`make retrain-check`),
hub-offline unattended runs, derived builders in `make analyze` (#47), and keepsake delivery
(#48). The voice-eval framework (`voice_eval` + `voice_candidates` history with corpus size
beside the score) is the standing yardstick.

---

## infra

64. **P1 · M · infra** — *context-safe local-LLM batches.* Pack prompt material by a token
    budget, not a fixed item count. Restate the instructions and output schema **after** the
    material, so a context window that drops the oldest tokens still keeps them. Use one
    tolerant JSON extractor (code fences, preamble, a missing closing bracket), and log
    `finish_reason` plus the head and tail of every reply that fails to parse. Callers:
    `psychoprofile` map, `predictions` extraction and verdicts. **Why:** see the execution
    table. The conductor sets no `num_ctx` for `gemma4:12b-it-qat`, and a 5-article batch is
    ~15k tokens. Whether the window is the cause is step 1 of plan 2026-12-01. *(queued)*
65. **P1 · S · infra** — *incremental prediction verdicts.* Carry an existing `llm_verdict`
    forward by `(article_slug, claim)`. Judge only new claims, unjudged claims and `pending`
    claims whose horizon has passed. When a batch fails to parse, split it and retry. A week
    with one new article should cost minutes, not a day. *(queued)*
68. **P2 · S · infra** — *psychoprofile map cache.* Cache each map batch's parsed result by
    the content hash of its articles, so one new article reruns one batch, not 38. The 12-06
    map phase took 6.1 h. Do this after #64 so it caches parsed results, not raw text.

## ingest

The ingest registry is the part of this codebase a second user would actually run (`goals.md`).
Keep it pure, offline and boring.

66. **P1 · S · ingest** — *accepted items become corpus.* `accept_item` writes the item's
    documents to `data/raw/` in the scraper's existing article shape and sets the manifest's
    existing `file` key, so `load_articles` and `training/prepare.py` see them.
    `training_exclusion` (PR #120) already decides what may train. This only removes the
    `unreadable` count. Supersedes the old #38 gap. *(queued)*
33. **P2 · S · ingest** — `.docx` handler (first user of the opt-in `ingest` extra after
    `pypdf`). Worth doing once #66 makes ingest pay.
36. **P2 · M · ingest** — image OCR handler with a confidence score. The `.pdf` handler
    already defers scanned pages to it (PR #122).
49. **P2 · M · ingest** — *source-discovery agent (C3).* **Proposes, never acquires.** It
    writes candidate records `{title, kind, url, evidence, confidence, how_to_obtain}` into a
    review queue, deduped against the manifest. Slices: 49a published books (catalogue
    metadata), 49b academic/course material, 49c the X archive-export handler (never a
    scraper), 49d talks/interviews (listing only), 49e Forbes gaps from the coverage audit.
    **Never build** terms-violating scraping, bot-detection evasion, CAPTCHA solving, paywall
    circumvention or automated downloading of copyrighted works. A source that needs one gets
    a candidate record with a legitimate `how_to_obtain` note instead.
37. **P3 · L · ingest** — audio/video transcription. **Parked:** no source material in hand,
    and spoken register needs the modality split before any voice training.

## analysis

The weekly column: current events in his voice, every claim citable, closing with his
adjudicated record on the subject. The unit is **positions** (#43, shipped).

46. **P1 · M · analysis** — *citation verifier / publish gate.* Pure, offline, **fails
    closed.** Every `[n]` resolves to a source in the evidence pack. Every quoted span appears
    verbatim in the cited article after **dropping** all whitespace (the corpus has glued
    words such as `caseagainstan`). Every paragraph carries a marker. *(queued)*
44. **P2 · M · analysis** — *subject selection from strength.* Score this week's headlines
    against `positions.json` (match × depth × adjudicated coverage × recency) and emit a
    numbered evidence pack. **Must be able to return "nothing this week."** Also puts
    `positions` into the weekly refresh as a derived builder (it is not in
    `DERIVED_MODULES` today). *(queued)*
56. **P2 · M · analysis** — *better retrieval* (reranking, hybrid BM25+dense, query
    expansion), measured offline against `eval/questions.json`. In ADR D19, plain+RAG landed
    closest to real on style, so improving the winning arm beats rescuing a losing one.
17. **P3 · S · analysis** — `entity_stance` is a sentiment mood ring, not a position. Replace
    the tab's content with the matching `positions.json` subject, or drop the tab.

## family

45. **P2 · L · family** — *the weekly column,* runner and draft. Compose/render core shipped
    (#125, first slice). The runner wires positions → selection (#44) → compose → **gate
    (#46)** → render → Gmail draft (D9). An unverified column is never rendered or drafted.
    Wiring it into the weekly job is `bin/` (owner).

## training

Fine-tuning at today's corpus size is settled: the un-tuned base beats its own adapter
(ADRs D17, D19, D20). The open questions are tokens and objective, not hyperparameters.

41. **P2 · M · training** — modality *conditioning* (a modality-aware system prompt). The data
    split and per-modality eval slices shipped in PR #120. Wait until a second modality exists
    in the corpus (needs #66).
62. **P1 · M · training** — LoRA continues, **gated on corpus growth** (owner's call
    2026-09-19). Do not spend a run on hyperparameter search at the current size.
    `make retrain-check` decides when tokens have grown.
54. **P2 · M · training** — DAPT on raw prose. Dataset shipped (#124: 483/112 records,
    335,602 tokens, 0 records over the window). The training run is local-GPU hours (owner).
52. **P3 · S · training** — re-run the D17 comparison with length-matched, repetition-
    penalized generation (defaults already in `voice_candidates`). It needs a paid T3 judge
    (owner).
55. **P3 · M · training** — synthetic preference pairs (DPO/ORPO): his passage vs a bland
    rewrite.
61. **P3 · M · training** — scale in-context exemplars (100, 200, as many as fit; curated vs
    retrieved vs random). **Parked by the owner 2026-09-19.** The arms keep running in
    `make voice-candidates`.

## docs / product seams

67. **P2 · M · docs** — *a subject profile, not literals.* `psychoprofile.MAP_PROMPT` and
    `predictions.VERDICT_PROMPT` name "Dr. George Calhoun" and a fixed topic list, and the
    alias map and distinctive-word list are hard-coded. Move them into one per-subject data
    file, read by the prompts. `weekly_column` already takes an `author` argument, so follow
    that seam (`goals.md` § *Assume a second subject*). Do it after #64, which rewrites
    those prompts anyway.

## scraper

No open items. The corpus produced only a handful of new columns in 2026, and the coverage
audit (#9) is shipped. Forbes gaps flow into #49e.

---

## Owner actions these depend on

- **The weekly's analysis outputs were discarded on 2026-12-11.** At 09:45 the live checkout
  was reset (`reset: moving to HEAD` in its reflog) while it was moved off
  `daily/2026-10-17-skipped`. That reverted the tracked `data/analysis/*.json` and `runs.jsonl`
  to the 2026-09-19 commit: 611 predictions and 181 articles, where the 12-07 weekly had
  written 642 and 186. The skip memory went with them, so the **12-13 weekly will likely
  recompute everything again (30+ h)**. Decide one durable rule: the weekly commits its
  refresh (`bin/`), or generated analysis leaves git. Until then, any sync of the production
  checkout can discard a week of compute. Check `git stash list` there in case the outputs
  were stashed rather than lost.
- **Conductor context window** (sibling repo `local-llm-conductor`): `config/models.yaml`
  sets no `num_ctx` for the T2 models. If plan 2026-12-01's probe confirms the window is the
  cause, raising it there is the cheapest fix. That repo is outside this builder's reach.
- **Why T2 got ~10× slower in November.** Per-batch verdict latency went from ~3 min (10-11)
  to ~37 min (12-06), with `gemma4:e4b ReadTimeout` fallbacks. Plans 1–2 cut the number of
  calls; they do not explain the per-call latency (Ollama version, memory pressure, or
  co-scheduled jobs on the Mac mini).
- **Material:** buy DRM-free copies of his books for `data/inbox/` (after #66 lands); ask him
  for his X archive export (49c) and what else exists (drafts, lecture decks, letters).
- **Roadmap #29's one-time provenance migration** of `data/manifest.json` is still pending.
  It changes the corpus manifest, so it is yours to run.
- **Waiting-on-owner PRs:** none open.

---

## retired / downgraded (2026-12)

- **#1–#28, #29–#32, #34, #35, #39, #40, #43, #47, #48, #50, #53, #57–#60, #63:** shipped
  (changelog, plans 0001–0011, PRs through #126). Removed from the list.
- **#42 operator console:** done. Plan 0011 closed by PR #119 (ADR D21).
- **#38 modality defaults:** dashboard breakdown shipped (#116) and training policy shipped
  (#120). The remaining raw-file gap is re-scoped as **#66**.
- **#26 and #51 (fine-tune ladder, comparable-base fine-tune):** settled by D15/D19. The
  historical text is in git.
- **#60 grading framework:** permanent and wired (scoreboard #112/#119, history jsonl).
  Nothing left to build.
- **#41 first slice:** shipped (#120). The remaining conditioning work stays as #41, P2,
  gated on a second modality.
- **The 2026-09-07 retired section:** older than three months. It remains in git history.
