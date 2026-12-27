# Changelog

Record of notable shipped changes. **The agent may only add a new entry; humans curate
existing entries.** The daily product-dev agent adds one dated entry for its own shipped work
and never edits or removes existing ones. Newest on top.

## 2026-12-27

- **Subject profile: byline names and author names** (roadmap #67, second slice). Two
  optional keys in `subjects/<name>.json` replace the last subject literals in the entity and
  ingest code. `byline_names` ("George Calhoun", "Calhoun", "Rafael", "Stevens" for Dad) are
  the byline and bio names the entity extractor picks up. `entity_graph`, `entity_stance` and
  `contradictions` had hard-coded them in two copies; they now build their default exclude as
  page furniture plus the profile's names. `author_names` (`["Calhoun"]`) replace the
  `_HIS_NAME = "calhoun"` constant in the `.docx`, `.epub` and `.pdf` handlers, so a second
  subject's own books are filed as theirs, not `other`, and Dad's are filed `other` for them.
  A profile without `author_names` files everything `other` (fails closed). For Dad, nothing
  changes: the three exclude sets are pinned to `main`'s literals in `tests/test_subject.py`,
  and the entity graph and contradictions built from the live corpus (190 articles) have the
  same sha256 on `main` and this branch. The non-subject warning now names the profile
  ("not Dr. George Calhoun"). Mutation pass: 9/9 killed.

## 2026-12-26

- **Weekly column: off-subject passages stay out of the evidence pack** (roadmap #45). The
  pack retrieves on this week's headline. On 12-20 that pulled oil and inflation pieces into a
  China column, and the citation gate could not catch it because every quote was genuine. New
  `analysis/pack_relevance.py` scores a retrieved article against the selected subject: the
  centred cosine to the mean vector of the subject's own claim articles, read from the sbert
  article index on disk, with no conductor call. `build_evidence_pack(..., relevance=)` keeps a
  passage from an article with none of his claims only at `MIN_RELEVANCE` 0.10 or above. An
  unscored passage is dropped. Claim articles are always kept, and retrieval over-fetches 3×
  so the drops do not leave the pack short. Drops are listed in `pack["relevance"]`, counted in
  the run record (`dropped_passages`) and printed by the dry run. They never reach the prompt.
  Calibration (live index, 107 subjects, leave-one-out over 240 held-out claim articles):
  recall 0.86 at 0.10. The four pieces that drifted the 12-20 column score −0.09 to −0.32.
  Two lexical rules were measured first and rejected (at best 0.70 recall while admitting
  20–50% of the corpus). Live smoke with BM25 retrieval: the China-exports pack loses its
  transitory-inflation, tariffs and Venezuela pieces and gains four China articles. The Fed
  and gas-price packs are unchanged.

## 2026-12-25

- **Embedder guard + hybrid retrieval harness** (roadmap #56, first slice). Measuring retrieval
  showed dense search was broken: the conductor answers `sbert-mpnet-v2` requests with
  `nomic-embed-text` (its embed fallback, same 768 dims), so live queries were compared against
  the sbert index from another vector space. Gold-set MRR was 0.024. `semantic_search`,
  `embedding_compare` and Ask Dad's `_fetchQueryEmbedding` now refuse a response whose `model`
  is not the one requested (`EmbedderMismatch`). New `analysis/hybrid_retrieval.py` (pure BM25
  + reciprocal-rank fusion) and `make retrieval-compare` (dense vs BM25 vs hybrid, corpus and
  queries embedded fresh with one model). Measured in nomic space on 13 gold queries: dense MRR
  0.859, BM25 0.833, hybrid 0.923 (2 wins, 0 losses, 11 ties; p=0.5, inconclusive). Production
  retrieval stays dense-only.

## 2026-12-24

- **LoRA early stopping.** The 2026-12-24 retrain kept its step-2000 adapter, 1,650 steps
  past the best validation loss: it scored 1.247 bits/byte on the fixed held-out set, where the
  step-350 weights scored 0.946. New `training/early_stop.py`, now the `train` step of
  `make retrain`, wraps mlx_lm's own `train_model` with a validation callback. It scores the
  **whole** validation set at every evaluation (`val_batches: -1`, overriding the YAML's 12,
  which sampled a different 12 passages each time and moved by ±0.2). It snapshots the exact
  weights that were scored to `best_adapters.safetensors`: mlx evaluates *before* step N's
  update, so the `000N_adapters` checkpoint is one step later. It stops after 4 evaluations
  with no improvement of at least 0.01, keeping `iters` as a cap. At the end it copies the
  best snapshot to `adapters.safetensors` and records the curve in `early_stop.json`.
  `--patience`, `--min-delta`, `--val-batches` and `--steps-per-eval` override it, and
  `make retrain ARGS="--run --no-early-stop"` restores plain `mlx_lm.lora`. A 4-step smoke on
  6 passages reloaded the kept adapter and reproduced its recorded validation loss exactly
  (3.732). Caveat: validation is the fixed evaluation set, so choosing on it makes a later
  test on that set slightly optimistic.
- **Source discovery, first slice: books** (roadmap #49a). New `ingest/discovery.py` and
  `make discover-sources` **propose** sources the corpus lacks and never acquire them.
  Candidate records `{title, kind, url, evidence, confidence, how_to_obtain}` go into their own
  review queue, `data/ingest/candidates/` (gitignored). A candidate is skipped when its title or
  URL is already in the manifest or waiting in the ingest queue. Ids hash the proposer's stable
  key, and files are created exclusively, so a reviewer's `status` edit (`wanted`, `dismissed`,
  `obtained`) survives every later run. The books proposer reads Open Library's catalogue
  search (metadata only) for the subject profile's name. It keeps works whose author matches
  the first and last name, scoring 0.8 when a profile topic appears and 0.5 with a namesake
  warning otherwise. `how_to_obtain` names the publisher and ISBN and says to buy a DRM-free or
  print copy for `data/inbox/`. `--search-file` runs offline and `--dry-run` writes nothing.
  A fresh-context review found two Important gaps, both fixed with tests that failed first.
  (1) A dismissed book came back when the catalogue reordered duplicate works; dedupe now also
  matches existing candidates by title and URL. (2) Substring topic matching gave a namesake
  0.8 ("force" in "Air Force"); a topic now needs all its words, as whole words. It also
  found eight minor issues (odd field types, name suffixes, a missing manifest, torn writes),
  all fixed. Mutation pass: 43/43 killed.
  Slice 49e (Forbes gaps) was dropped for now. Tonight's live coverage audit found 184/184
  articles present, and its Wayback CDX source is one the scraper already uses, so it cannot
  show what the scraper missed.

## 2026-12-23

- **Psychoprofile map cache** (roadmap #68). `psychoprofile.MapCache` keeps one parsed map
  analysis per article in `data/analysis/psychoprofile_map_cache.jsonl`, an append-only,
  gitignored file. The key is the cache version, tier, map prompt templates (including the
  subject's name) and the article's trimmed prompt block. Only uncached articles are batched.
  On the live corpus (186 articles, each its own batch since #64), a week with one new article
  now makes 1 map call instead of 186, wherever its date falls. A reply is cached only when it
  maps 1:1 onto its articles: right count, every task key, each title naming its own article.
  Replies from the `gemma4:e4b` fallback are never cached, because its window keeps only the
  prompt's tail. Other replies are still used for that run. Malformed or torn cache lines are
  skipped, and the next write starts a fresh line. Hits and misses are recorded in the result,
  the log and `runs.jsonl`, and `--dry-run` estimates only the uncached articles. Live smoke
  (T2, two real articles): the first run made one map call (49 s) and cached both; the second
  made none and returned identical analyses.

## 2026-12-22

- **Synthetic preference pairs** (roadmap #55, first slice). New `training/preference.py` and
  `make preference-prep` build DPO/ORPO pairs, `{"prompt", "chosen", "rejected"}`. The prompt
  is his opening sentence in the continue-passage shape, with no persona. `chosen` is his
  remainder, and `rejected` is a tier-1 bland rewrite of that same remainder, so a pair differs
  in voice, not content. Replies are refused when they are empty, outside 0.75–1.33× his word
  count (one retry gives the model both counts), near-copies (over half his 6-grams), or missing
  most of his figures. The preflight refuses a set whose mean length ratio leaves 0.9–1.1,
  because DPO would learn length instead of voice. Rewrites are cached by prompt version, so
  reruns are free and `--limit` spreads the build across nights. The cleaned-body + article
  split moved into `dapt.load_split_bodies`, so the instruction, DAPT and preference sets share
  one split; the DAPT staging is byte-identical. First live run: 20 of 1,915 passages, 19.7 s
  each, 9 kept, mean ratio 0.826. The gate refused it, so the rewrite prompt's length control
  is the next step before the ~10 h full build.

## 2026-12-21

- **Subject profile, not literals** (roadmap #67). Who the archive is about now lives in a
  per-subject data file, `subjects/george-calhoun.json` (name, outlet, role, topics, and the
  curated entity alias groups). The new `analysis/subject.py` loads it and fails loud on a
  missing, unknown or blank key. The psychoprofile map/reduce prompts and profile heading,
  the predictions extract/verdict prompts, `weekly_column.DEFAULT_AUTHOR` and
  `entity_aliases.ALIASES` all read it. **Nothing changes for Dad**: every prompt is
  byte-identical to `main`, which `tests/test_subject.py` checks with sha256 values captured
  before the change, and the alias map equals the old dict. A second subject is a new file,
  selected with `DIGITAL_DAD_SUBJECT`, and its prompts contain no Calhoun or Forbes. Its
  alias groups are checked at import against `canonicalize` itself, so a variant that could
  never match or a canonical that isn't a fixed point fails loud. Still literal: the prompts'
  pronouns ("he", "his").

## 2026-12-20

- **Weekly column runner** (roadmap #45). New `analysis/weekly_column_run.py` chains subject
  selection → evidence pack (retrieved with this week's headline) → compose at T2 → citation
  gate → render. The spec's three outcomes now behave differently on purpose. **Nothing this
  week** exits 0 with no email. **Unverified** exits 3 and writes only
  `failed_weekly_column_<date>.json`, with nothing rendered. **Verified** writes
  `weekly_column_<date>.{html,json}`. No headlines (feeds down) exits 2. Every outcome logs
  one `weekly_column.jsonl` record. `weekly-column` is now a delivery kind that drafts the
  email named by the newest record, and only a verified one. So a failed or quiet week
  withdraws last week's column instead of leaving it to be sent as current. `make weekly-column` runs it
  (`--dry-run` prints the prompt, `--offline` needs no conductor), and `make send-weekly-column`
  is the D9 dry run. The first live run, against scratch copies of the corpus, picked
  `china-economy` for "China Fends Off Another Push to Curb Its Cheap Exports". It passed the
  gate on the first draft in 73 s, with five quotations checked verbatim. Retrieving on the
  headline alone also pulled in three oil and inflation pieces, so half the column drifts off
  China. That is a retrieval-quality follow-up (#56). Not wired into the weekly job (`bin/`,
  owner).

## 2026-12-19

- **Weekly column subject selection** (roadmap #44, plan 2026-12-05). New
  `analysis/subject_selection.py` scores this week's headlines against `positions.json` as
  match × depth × adjudicated coverage × recency, and returns `None` ("nothing this week")
  under `MIN_SCORE` 0.20. `make select-subject` prints the top 5. Calibrating on 34 real
  headlines turned up a defect: on raw sbert cosine, the deepest subjects matched every
  headline (`fed-policy` scored 0.48 against a James Bond game). Match is now the best single
  claim or name, measured after centring on his mean claim. Afterwards every off-topic headline
  scored ≤ 0.128, and the 6 that cleared 0.20 all got the right subject. `positions` stays
  outside the derived builders, so the weekly refresh stays offline (no conductor) and doesn't
  rewrite the tracked `positions.json` every week; rebuild it by hand with `make positions`
  (it sits at 611 claims while predictions are at 642). There is still no runner (#45).

## 2026-12-18

- **Citation gate for the weekly column** (roadmap #46, plan 2026-12-04). New
  `analysis/citation_gate.py` checks a composed column against its evidence pack and fails
  closed. Every paragraph must cite a source, every `[n]` must exist in the pack, and every
  quotation of four or more words must appear word for word in an article that paragraph cites.
  Matching ignores spacing, quote marks, dash style and case, because the raw corpus has glued
  words (`caseagainstan`) and inner quotes. Over all 186 raw articles, 930/930 genuine 8-word
  passages passed and 930/930 copies with one word changed were rejected. `weekly_column` gains
  `compose_verified`, which re-asks the model with the gate's errors and raises
  `UnverifiedColumn` after 3 failed drafts. There is still no runner (#45).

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

## 2026-12-15

- **Incremental prediction verdicts** (roadmap #65, plan 2026-12-02). The Track Record
  verdict pass re-judged all ~640 claims in 43 batches whenever the corpus changed, which
  made the 11-15, 11-22 and 12-06 weekly runs last 29–35 h. It now judges only new claims
  and `pending` ones last asked 28+ days ago, and carries every settled verdict. Over a copy
  of today's `predictions.json` the next run makes 2 calls (the 30 claims that never got a
  verdict) instead of 43, and the run after that makes none. A batch reply that can't be
  parsed is split and retried down to single claims instead of losing 15 verdicts, and
  `python -m analysis.predictions --rejudge-all` forces a full re-audit. Human and evidence
  verdicts are never touched. Replies are now matched to claims ignoring case, spacing and
  punctuation. 14 of the 30 never-judged claims contain curly quotes or dashes, which the
  model straightens when it echoes them back. A conductor error now fails only its own
  batch instead of aborting the run.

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
