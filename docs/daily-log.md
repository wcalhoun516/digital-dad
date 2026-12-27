# Daily log

Working memory for the daily product-dev agent (`scripts/daily_routine_prompt.md`).

---

## How to add ideas

You have three ways to influence what the agent builds, in **priority order** (the agent
prefers earlier ones):

1. **Pre-baked plan (hot path, highest priority).** Drop a `NNNN-slug.md` implementation plan
   into [`plans/ready/`](plans/ready/). The agent executes the *oldest* one first via the
   `superpowers:executing-plans` skill, then moves it to `plans/done/`. Best for work you've
   already thought through.
2. **User pin (middle priority).** Add a line under `## User pins` below. The agent works the
   **first unchecked `[ ]`** pin. Best for "just do this next" without writing a full plan.
3. **Roadmap (cold path, lowest priority).** Add/raise an item in
   [`roadmap.md`](roadmap.md). When there's no plan and no pin, the agent picks the
   least-recently-worked category and pulls the highest-priority item from it.

The agent opens **one small draft PR per day**, never merges, never pushes to `main`. Review
the PR during the day; merge it yourself if you're happy.

---

## User pins

Add tasks here as `- [ ] description`. The agent takes the first unchecked one. Check it off
(`- [x]`) once its PR merges, or delete it.

- [ ] (no pins yet)

---

## Run history

**Chronological — oldest first, newest at the bottom.** The agent appends one entry per run at
the **very end of this file**. It tallies the `Category:` of the last 7 entries (the bottom 7)
to decide the least-recently-worked category for cold-path selection.

> **Never delete an existing entry.** If a rebase or merge conflicts here, the resolution is
> always **keep both** and order by date — two runs appending on the same day is not a choice
> between them. Five entries (PRs #92–#96) were silently lost on 2026-09-19 exactly this way,
> which corrupted the category tally that drives cold-path selection.

Format:
```
### <YYYY-MM-DD> — <Category> — <Status>
- PR: <link or #num> (or "skipped" / "none")
- Source: <plan:ready/NNNN | pin | roadmap:#N | resume>
- Summary: <one line>
```

<!-- entries below -->

### 2026-05-30 — infra — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/1
- Source: plan:ready/0001
- Summary: Added pytest + ruff dev deps, `tests/` scaffold with 27 characterization tests
  (scraper/analysis utils + corpus-fingerprint), and `make test/lint/fmt/verify`. Plan moved
  to `plans/done/`.

### 2026-06-02 — infra — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/3
- Source: plan:ready/0002
- Summary: Added `.github/workflows/verify.yml` (runs `make lint`/`make test` on PRs + pushes
  to main, with a guard that fails loudly if 0001's make targets are missing) and a CI status
  badge in `README.md`. Plan moved to `plans/done/`.

### 2026-06-03 — family — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/5
- Source: plan:ready/0003
- Summary: On This Day approval-gated delivery (approach 1, per D9). New
  `analysis/delivery.py` (recipient parsing + payload + dry-run, TDD'd with 14 tests),
  refactored `bin/create_gmail_draft.py` onto it with `--dry-run`, added
  `make send-on-this-day` owner approval gate + README docs. Plan moved to `plans/done/`.

### 2026-06-04 — analysis — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/6
- Source: plan:ready/0004
- Summary: Track Record human-adjudication layer (plan 0004 steps 2-4). New
  `analysis/adjudicate.py` — status precedence (human > llm > status), `apply_adjudication`
  writeback, resumable `python -m analysis.adjudicate` CLI + `make adjudicate`, TDD'd with 24
  tests. Dashboard now lets a family ruling win (family-confirmed marker). Deepened with
  confidence calibration (`calibration_report` + `conviction_boards`, `--report`, roadmap #12).
  Plan 0004 left in `ready/` — step 1 (web-search verdict backfill) is a future run.

### 2026-06-07 — dashboard — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/9
- Source: plan:ready/0006
- Summary: Mobile-responsive dashboard, first slice (plan 0006 step 1). Added the dashboard's
  first `@media` layer to `dashboard/template.html`: scrollable 9-tab nav, fluid header/padding
  + scaled type at 768/480px, single-column chart grid, horizontally-scrollable wide tables.
  Deepened by giving the fixed 400×400 radar a `viewBox` so it scales on phones, and recorded
  the CSS-foundation-first approach (D3 resize deferred to step 2) as ADR D13. TDD'd with 6
  tests (`tests/test_dashboard_responsive.py`); verified via `make verify` (lint + 71 tests +
  dashboard build). **Live phone-width browser pass not run** (headless, no preview tooling) —
  reviewer should eyeball ~375px before merging. Plan left in `ready/` (only step 1 done).

### 2026-06-08 — dashboard — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/13
- Source: plan:ready/0006
- Summary: Plan 0006 step 2 — D3 charts re-render on viewport change. Added a debounced
  window `resize` handler that re-renders the active chart tab so the pixel-sized charts
  (theme map, timeline) re-measure their container after a resize / phone rotation. Made
  `renderThemeMap`/`renderTimeline` idempotent (clear SVG + legend; sentiment toggle uses
  `onclick =` not `addEventListener`) so a redraw can't stack duplicate nodes/axes/listeners.
  Redraw is limited to a `RESIZE_REDRAW_TABS` set (themes, timeline) so interactive tabs
  (Ask Dad, Corpus) keep in-flight state; radar/linguistic already scale via viewBox (D13).
  TDD'd with 8 new structural tests (`tests/test_dashboard_responsive.py`); recorded the
  approach as ADR D14. Verified via `make verify` (ruff + 112 tests + dashboard build).
  **Live phone-width browser pass not run** (headless, no preview tooling) — reviewer should
  rotate/resize a real ~375px viewport before merging. Plan 0006 left in `ready/` (steps 3–4
  — table reflow + dual-breakpoint device verification — remain).

### 2026-06-09 — dashboard — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/14
- Source: plan:ready/0006
- Summary: Plan 0006 step 3 — the Raw Corpus table (the one remaining wide
  `<table>`; Track Record already renders as cards) now reflows into labelled
  cards at ≤480px instead of forcing a horizontal scroll. Header visually hidden,
  cells block-level, each field name drawn from a new `data-label` via
  `td::before`; long titles wrap, and empty theme/tags cells are hidden
  (`td:empty`) so a card never shows an orphan label. Gives a 3-step ladder:
  desktop table → ≤768px scroll → ≤480px cards. TDD'd with 5 new tests
  (`tests/test_dashboard_responsive.py`, now 117 total). Verified via `make verify`
  (ruff + 117 tests + dashboard build) and confirmed the built index.html carries
  the change. **Live phone-width browser pass not run** (headless, no preview
  tooling) — reviewer should eyeball ~375px Raw Corpus before merging. Plan 0006
  left in `ready/` (step 4 — dual-breakpoint device verification — remains).

### 2026-06-10 — dashboard — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/15
- Source: plan:ready/0006
- Summary: Plan 0006 step 4 (don't regress desktop; verify both breakpoints) — the live
  phone-width browser pass that steps 1–3 each deferred as "no preview tooling." Playwright +
  Chromium turned out to be available in `.venv`, so added `viz/verify_responsive.py` (run via
  `make verify-responsive`): a headless-Chromium harness that renders the *built* index.html at
  desktop (1280×900) and phone (375×812) and asserts no horizontal overflow, a clean JS console,
  the corpus table staying a real table on desktop while reflowing to labelled cards on a phone,
  and step-2's resize-redraw surviving a live desktop→phone transition. **10/10 checks passed**;
  screenshots confirm the card reflow. Pure pass/fail report logic TDD'd (3 tests, 120 total);
  harness kept out of `make verify` (CI has no browser; it SKIPs cleanly when Chromium is absent).
  This **completes plan 0006** — moved to `docs/plans/done/`. The whole `plans/ready/` queue now
  has 0007 (RAG faithfulness eval) as the next hot-path item.

### 2026-06-13 — scraper — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/18
- Source: roadmap:#8
- Summary: Roadmap **#8 — manifest integrity checker** (`scraper/manifest_check.py` + `make
  manifest-check`). **Cold-path pick:** the hot-path queue is stalled — plans 0007/0008 are
  done-pending-merge on PRs #16/#17, and 0008's next step (26b baseline capture) is blocked on
  those merges *and* an owner-gated paid eval, so nothing in `plans/ready/` is runnable unattended
  without duplicating PRs #16/#17. Picked the least-recently-worked category (last 7 runs:
  dashboard×4, training/analysis/family×1; scraper/docs/infra never appeared) and chose scraper #8
  because it directly addresses PR #17's surprising find. Pure `audit_manifest` (TDD'd offline)
  detects duplicate slug/url/content_hash, missing content_hash, manifest↔disk drift
  (missing/orphaned files), and total_articles count drift; `run()` adds `--json` (machine output)
  and `--strict` (exit 1 on issues, for a future CI/pre-commit gate — #5) while staying report-only
  (exit 0) by default so it never turns `make verify` red. 25 new tests (145 total); `make verify`
  green. **On the real corpus it confirms PR #17 exactly: 23 duplicate slugs** — root cause is the
  scraper de-duping manifest entries by **URL not slug** (`scraper/__main__.py`), so an article
  rediscovered under a variant URL appends a second entry. Also surfaced **1 duplicate
  content_hash** (the `george-calhoun` author-listing page scraped twice) and **168 entries
  missing `content_hash`** (scraped before that field existed); no missing/orphaned files.
  Documented findings + root cause in a new `scraper/README.md`. The checker only *reports* — the
  manifest de-dup + content_hash backfill it exposes are separate owner-reviewed follow-ups.

### 2026-06-16 — training — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/21
- Source: plan:ready/0008
- Summary: Plan 0008 step **26d — voice-fidelity eval harness, first unattended-friendly slice.**
  Hot-path pick (0008 still the only plan in `ready/`). 26d's live judge (T3) + the `finetuned`
  candidate both need owner-interactive compute (the 26c adapter isn't trained yet), so — like
  26b/26c — I shipped the **verifiable deterministic half**: new `analysis/voice_eval.py`, a blind
  A/B/C ranking harness modeled on `analysis/rag_eval.py`'s injected-seam pattern. For each
  held-out prompt it anonymizes candidate passages (`real`/`rag`/`finetuned`) to labels A/B/C with
  a **seeded, reproducible** shuffle, has a judge rank them by Calhoun-voice, then un-blinds and
  aggregates **win-rate / avg-rank / head-to-head** (`finetuned_over_rag`) per source. TDD'd: 25
  tests (`blind_candidates`, tolerant `parse_ranking`, `unblind_ranking`, `evaluate`, `aggregate`,
  `render_markdown`, `write_report`). Live `judge` seam (conductor T3) + `make voice-eval` CLI gated
  on conductor reachability (paid-call safety, mirrors rag-eval); plus a trials-input template
  (`eval/voice_trials.example.json`) and a README section. `make verify` green (204 passed +
  dashboard build). **Deliberately self-contained off `main`:** I *deferred* folding in
  `style_metrics` (which lives in #20's still-unmerged `training/finetune_config.py`) so this PR has
  **no dependency on unmerged code** — noted as the next seam for a future slice. **Not done in 26d:**
  the live A/B run itself (needs the trained adapter + the real `finetuned`/`real`/`rag` candidates,
  owner-interactive). Plan 0008 stays in `plans/ready/` (26c training + 26d live run remain; 26e–26f
  after). NB: 26b (#19) and 26c (#20) are still unmerged ahead of this.

### 2026-06-19 — training — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/25
- Source: plan:ready/0008
- Summary: Plan 0008 step **26d prep** — a deterministic builder that seeds the voice-eval's
  input. The 26d harness (#21, on `main`) consumes `eval/voice_trials.json`, but the only input
  today is the hand-authored placeholder `eval/voice_trials.example.json`. New
  `analysis/voice_trials.py` + `make voice-trials` turns 26a's `data/training/heldout.jsonl` into
  a real `voice_trials.json` **skeleton**: each trial's `prompt` (held-out user turn) + a
  length-balanced `real` Calhoun excerpt filled in, `rag`/`finetuned` left as paste-here
  placeholders for the owner. **Leakage-free by construction** (prompts come from the held-out
  split, which 26a already builds to exclude the #25 RAG-eval articles). Pure/offline (stdlib,
  no conductor, no paid T3 — safe unattended). `--limit`/`--seed` for reproducible sampling;
  malformed records skipped. §8.5 deepen: `real` prefers a **sentence boundary** (else word +
  ellipsis) so a mid-thought fragment can't tip the blind judge that it's an excerpt. The
  generated file embeds real bodies → **gitignored** like `heldout.jsonl`; committed deliverable
  is builder + 15 TDD tests + make target + README. **No dependency on the unmerged #23/#24** —
  branches off `main`. `make verify` green (**250 tests**, +15). Verified on the real split (8
  trials `v01..v08`, fed straight into `voice_eval.evaluate` — accepted). Plan 0008 stays in
  `plans/ready/`: 26c training, 26d live judged run, 26e (`models.yaml`), 26f (decide) all remain
  owner-interactive. Owner's next step: `make voice-trials`, paste the two model answers, run
  `make voice-eval`.

### 2026-06-20 — training — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/26
- Source: plan:ready/0008
- Summary: Plan 0008 step **26e — register the fine-tune + let Ask Dad answer via it behind a
  flag (default off).** The conductor `models.yaml` registration lives in the **sibling**
  `local-llm-conductor` repo (out of scope for an unattended run), so I shipped the in-repo,
  deterministic half: the plumbing that lets the owner flip the fine-tune on once registered,
  with **zero behavior change until then**. (1) `analysis/geo_llm_status.py` now reads an
  owner-dropped marker `data/analysis/geo_llm_registration.json` (`finetune_registration`),
  replacing the hardcoded `"adapter": False` — it surfaces a `finetune` block in `geo_llm.json`
  and flips the 26e pipeline step to **done** when present (None/absent → stays not-done). (2)
  Ask Dad grows a **self-revealing, default-off** "Geo-LLM fine-tune" toggle in
  `dashboard/template.html`: hidden until `GEO_LLM_DATA.finetune.model_id` exists, and even when
  shown it defaults off → the chat keeps the existing RAG `model:"auto"` route; flipped on, the
  request routes to the registered `model_id` (+ the marker's optional `function`/`tier`). (3)
  Marker gitignored (owner/local, mirrors the sibling `models.yaml`); toggle + marker schema
  documented in `training/README.md`. §8.5 deepen: the reader tolerates a **malformed
  hand-authored marker** (invalid JSON / non-object → "not registered") so an owner typo can't
  take the whole Geo-LLM tab snapshot down. TDD'd: +12 tests (`tests/test_geo_llm_status.py`
  registration + 26e-flip; new `tests/test_dashboard_geo_flag.py` for the toggle plumbing).
  `make verify` green (**324 passed**, ruff clean, dashboard smoke build). End-to-end smoke:
  dropped a temp marker → `finetune` populated, 26e flips to done (5/6), built `index.html`
  inlines `model_id` (toggle reveals); removed it → reverts to `null`. **Still owner-interactive
  (not done here):** the `models.yaml` edit in `local-llm-conductor`, and 26f's live judged
  fine-tune-vs-RAG decision. Plan 0008 stays in `plans/ready/` (26f remains).

### 2026-06-25 — docs — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/31
- Source: roadmap:#28
- Summary: Roadmap **#28 (P3·S·docs)** — two contributor docs that capture knowledge previously
  only derivable by reading source. **Cold-path pick:** no unattended-runnable hot-path step
  left (0008's 26c/26d need owner compute, 26e is a sibling-repo `models.yaml` edit, 26f shipped
  in #30), no user pins, and `docs` is the least-recently-worked category (never appears in the
  last-7 run history). (1) `docs/conductor-contract.md` — the **formal** LLM contract behind
  `architecture.md §3`'s overview: exact chat + embeddings call shapes, return values,
  `model="auto"` + `(tier, function)` routing, `model_used` extraction via `model_extra`, the
  retry convention, tiers table (T1/T2/T3 + the paid-T3 `allow_remote` guard), and error modes
  incl. the `_conductor_up()` health-check seam used by the owner-gated eval CLIs (exit-2 abort).
  (2) `docs/runbooks/adding-an-analysis-module.md` — step-by-step for the next module
  (roadmap #13–#17): the `run(articles)` shape + shared `utils` helpers, the three-edit
  `__main__.py` wiring with `_should_run`/`_log_run` (fingerprint-skip for free), optional
  dashboard injection (`PLACEHOLDERS` + `_EMPTY_DEFAULTS` + template placeholder), and offline
  testing. Both linked from `docs/INDEX.md` (new "Contributor guides" section) and back-linked
  from `architecture.md` §2/§3. All facts verified against source
  (`analysis/{__main__,utils,predictions,semantic_search,psychoprofile,rag_eval}.py`,
  `viz/build_dashboard.py`, `Makefile`). Pure docs — no code, no conductor, no compute.
  `make verify` green (**333 passed**, ruff clean, dashboard smoke build). Roadmap #28 is a
  human-curated file the agent can't edit, so marking it `(done)` is left to the owner.

### 2026-07-01 — scraper — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/38
- Source: roadmap:#9
- Summary: Roadmap **#9 (P2·M·scraper)** — coverage audit vs the author index. New
  `scraper/coverage_audit.py` is the outward-looking mirror of `manifest_check` (#8): it compares
  the URLs we **have** (`data/manifest.json`) against a **discovered** set (the author's full
  Forbes footprint via Wayback CDX) and reports what's missing and *when* — `missing_urls`,
  `by_month` `{have, discovered, missing}`, `gap_months`, and contiguous `missing_ranges`
  (`2021-03..2021-04`). Pure `audit_coverage(manifest_articles, discovered_urls)` +
  `parse_article_url` (scheme-/www-/query-insensitive canonical keys from the
  `/YYYY/MM/DD/slug/` path) + `contiguous_month_ranges` + `format_report`, all TDD'd (31 new
  tests, offline). Live Wayback discovery sits behind an injectable seam (`discover` callable /
  `--urls-file`) so tests stay network-free. `run()` + `python -m scraper.coverage_audit` CLI
  mirrors `manifest_check`: report-only exit 0 by default, `--strict` gates CI, `--json` for
  machines. Added `make coverage-audit` + a `scraper/README.md` section. **Cold-path pick:**
  no ready plan, no user pins, and `scraper` was the least-recently-worked non-piled-on category
  with a not-started P2 (`docs` #28 already merged in #31; `analysis`/`family` had fresh open
  PRs #34/#32). Live smoke: 264 CDX URLs → 176 keys vs manifest's 176 → **100% coverage** today,
  corroborating #8's duplicate-slug finding. `make verify` green (377 passed, ruff clean,
  dashboard builds).

### 2026-07-06 — analysis — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/43
- Source: roadmap:#14
- Summary: Roadmap **#14 (P2·L·analysis)** — **entity co-occurrence graph**, first slice: the
  pure/offline **builder** (D3 network viz deferred to a later slice). New
  `analysis/entity_graph.py` reads `entities.json`'s `per_article` lists and emits committable
  `entity_graph.json` — nodes = people/orgs (`article_count`/`total_mentions`/`degree`), edge
  weight = shared-article count, plus `top_pairs`. **§8.5 deepen:** a default, overridable
  boilerplate **exclude** set (author byline "George Calhoun/Calhoun/Rafael/Stevens" + photo
  credits "Getty Images/AFP") so the graph reflects who he *writes about* — on the real corpus
  this cut noise edges 317→201 and surfaced the real hubs (Fed, Powell, Treasury, PCE, Jack Ma,
  Ant, Larry Summers). `run()` + `python -m analysis.entity_graph` CLI (`--dry-run`, `--top`,
  `--min-cooccur`, `--min-mentions`, `--exclude`/`--no-exclude`) + `make entity-graph` +
  architecture doc note. TDD'd: +21 tests (`test_entity_graph.py`). `make verify` green (**457
  passed**, ruff clean, dashboard builds); real corpus → 40 nodes / 201 edges, artifact valid.
  **Cold-path pick (stale-log correction):** `plans/ready/` holds only 0008 (26c–26f
  owner-interactive/paid/sibling-repo); no pins. The run history here is **missing the merged
  06-26/06-27/06-28 entries** (`#32` year-in-review, `#34` intellectual-arc, `#35`
  conductor-preflight — a stale-merge log regression), so rotation was computed from **merged
  code on `main`**: within `analysis`, #11 (P1) is the owner-gated paid backfill
  (`verdict_backfill.py` exists) and #13 is merged (`intellectual_arc.py`), leaving **#14** the
  top unstarted, unattended-safe item. **Env note:** started on a dirty
  `daily/2026-07-05-reading-room` tree (not `main`); its uncommitted local extras (a
  `serve_dashboard.py` tweak + regenerated data, not part of PR #42) were **stashed**
  (recoverable, `stash@{0}`) to cut this branch cleanly off `origin/main`. **Future slices (in
  PR):** entity alias-merging (Fed / the Federal Reserve / Jerome Powell), per-node neighbor
  lists, and the dashboard D3 network tab.

### 2026-07-07 — infra — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/44
- Source: roadmap:#5
- Summary: Roadmap **#5 (P3·S·infra)** — **pre-commit hooks**. New `.pre-commit-config.yaml`
  with two `repo: local` hooks (no network fetch — they reuse the pinned `.venv` tools):
  **ruff check** on staged `tests/` (mirrors `make lint`/`verify`'s `LINT_PATHS := tests`) and a
  **JSON-validity** check on staged `data/analysis/*.json` so a malformed analysis artifact can't
  be committed. New TDD'd `tools/check_analysis_json.py` (pure `find_invalid()` + a CLI that takes
  pre-commit's staged filenames and gates on exit code; stdlib-only) + `make lint-json` (standalone
  runner) + `make hooks` (installer) + `pre-commit` added to `[dev]` deps + a README "Developing"
  section. **Scoping decisions:** (1) the JSON regex `\.json$` deliberately excludes committed
  `runs.jsonl` (JSONL, not JSON) and `.gitkeep`; gitignored artifacts (`embeddings*`,
  `geo_llm_registration`) never stage. (2) **Dropped a ruff-*format* hook** I first drafted:
  running it `--all-files` reformatted 14 pre-existing test files (+726/-308) — the committed tests
  aren't `ruff format`-clean and a repo-wide sweep is out of scope, so I matched the repo's actual
  enforced policy (`make verify` runs `ruff check`, not `ruff format`; formatting stays on-demand via
  `make fmt`). This keeps `pre-commit run --all-files` **green out of the box**. **§8.5 deepen:** +13
  tests incl. the real subprocess CLI contract pre-commit relies on, `main([])` default-glob mode,
  unicode + bare-scalar validity, and a pre-commit-guarded integration test that runs the actual
  configured hook against the real corpus (skips cleanly where pre-commit is absent, like the
  responsive check). **Verification:** `make verify` green (**517 passed**, ruff clean, dashboard
  builds); `pre-commit validate-config` OK; `pre-commit run --all-files` → both hooks Passed;
  `make lint-json` exit 0. **Cold-path pick:** `plans/ready/` holds only 0008 whose remaining steps
  (26c QLoRA train / 26d live judged run / 26f decide) are all owner-interactive/paid/compute — not
  unattended-safe; no user pins. Category rotation over the last 7 runs (training×3, scraper×2,
  analysis×1, docs×1) left **infra/dashboard/family** absent; infra was least-recently-worked
  (last 2026-06-02) and its only remaining items are P3 (#5 here, #7 structured logging) — picked #5
  (smaller, fully offline/deterministic). **Backlog:** 4 open `daily/*` PRs, all stale
  `[skipped] backlog full` markers (#40/#39/#37/#36) — under the 5 threshold so work proceeded;
  owner should close those skip markers to keep the count down.

### 2026-07-08 — scraper — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/45
- Source: roadmap:#10
- Summary: Roadmap **#10 (P3·M·scraper)** — **richer per-article metadata**, first slice: the pure,
  offline **extraction helpers** (D3 network viz / re-scrape deferred). New `extract_metadata(soup,
  url)` in `scraper/forbes_requests.py` pulls **canonical_url** (`<link rel=canonical>` → `og:url` →
  page URL, relatives resolved via `urljoin`), **published_date** (`article:published_time` → `<time
  datetime>` → `/YYYY/MM/DD/` path), **updated_date** (`article:modified_time` → `og:updated_time` →
  `""`), **section** (`article:section` → last `[class*=breadcrumb]` link → `""`), and **byline** +
  **byline_variants** (dedup across `meta[name=author]`, non-URL `article:author`, and
  `[rel=author]`/`[class*=author]`, first-seen order). Wired into `extract_article` via
  `**extract_metadata(...)`, preserving the existing keys — so the corpus back-fills these fields on
  the **next** `make scrape` (this is an extraction change, **not** a re-scrape; no regenerated data
  committed). TDD'd offline: +26 tests (`tests/test_forbes_metadata.py`) built from inline HTML
  fixtures. **§8.5 deepen:** source-precedence (published_time beats a stale `<time>`; modified_time
  beats og:updated), href whitespace stripping, whitespace-only/duplicate byline dedup, empty-
  breadcrumb section, and a monkeypatched **`extract_article` wiring** test proving the metadata flows
  into the merged article dict (+ 403/503 still return `None`). Also ruff-fixed the file's pre-existing
  unsorted import block (it was never gated — `make lint` only checks `tests/`). **Verification:** `make
  verify` green (**543 passed**, up from 517; ruff clean; dashboard builds). **Cold-path pick:**
  `plans/ready/` holds only 0008 whose remaining steps (26c QLoRA train / 26d live judged run / 26f
  decide) are owner-interactive/paid/compute — not unattended-safe; no user pins. Rotation was computed
  from **merged `main`** (the log is stale — missing the merged 06-26 #32 family, 06-27 #34 analysis,
  06-28 #35 ops, 07-04 #41 family, 07-05 #42 dashboard runs): by daily-date the last runs were infra
  (07-07), analysis (07-06), dashboard (07-05), family (07-04), scraper (07-01), ops (06-28). **family
  is now fully drained** (#22/#23/#24 all shipped), so the roadmap's family-payoff emphasis is
  exhausted; training (06-20) is least-recent but its only open item #27 is compute/conductor-heavy, and
  docs is drained — leaving **scraper #10** the least-recently-worked category with a clean,
  fully-offline unstarted item. **Backlog:** 4 open `daily/*` PRs, all stale `[skipped] backlog full`
  markers (#40/#39/#37/#36) — under the 5 threshold so work proceeded; owner should close those skip
  markers to keep the count down. **Future slices (in PR):** re-scrape/back-fill the existing corpus,
  surface the new fields in the manifest + dashboard, and add a byline-normalization pass.

### 2026-07-12 — analysis — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/49
- Source: roadmap:#16
- Summary: Roadmap **#16 (P3·S·analysis)** — **"Calhoun-isms": most quotable/aphoristic sentences per
  theme.** New `analysis/calhoun_isms.py`, a deterministic/offline builder modeled on `entity_graph.py`
  (#14): reads `themes.json`'s per-article theme assignments + the corpus bodies, scores every sentence
  with **transparent heuristics**, and emits `calhoun_isms.json` (top aphorisms per theme + an overall
  board). Gate (`is_quotable`): declarative, memorable word band (8–30), capitalized, no
  antecedent-needing opener (`But`/`This`/`It`/…), no URL noise. Score (`quotability_score`,
  deterministic additive): length term peaking ~14 words + bonuses for absolutes
  (`always`/`never`/`no one`), a definitional `X is …`, and contrast; penalties for attribution
  ("Powell said") and newsy digits. `run()` + `python -m analysis.calhoun_isms` CLI
  (`--dry-run`/`--top`/`--min-words`/`--max-words`/`--min-score`) + `make calhoun-isms` + architecture
  note. **§8.5 deepen:** `--min-score` filler filter + overall-board dedup-by-text. **TDD'd:** +24 tests
  (`tests/test_calhoun_isms.py`). **Licensing:** the artifact embeds body-text excerpts, so it's
  **gitignored** (regenerate on demand), mirroring `reading_room.json`. **Verification:** `make verify`
  green (**567 passed**, up from 543; ruff clean; dashboard builds); real-corpus smoke → 9 themes / 199
  articles, genuine aphorisms surfaced, 33 KB valid JSON correctly ignored by git. **Cold-path pick:**
  `plans/ready/` holds only 0008 (26c/26d/26f owner-interactive/paid/compute — not unattended-safe); no
  user pins. PR #48 (07-11 ops/structured-logging, on its own unmerged branch) is
  ready-for-review-but-unmerged, so §3 didn't resume it and a parallel logging PR off `main` would
  conflict. Rotation (last worked by category, from merged `main` + known open PRs): ops 07-11, scraper
  07-08, infra 07-07, analysis 07-06, dashboard 07-05, family 07-04 — training (06-20)/docs (06-25) are
  drained or conductor-heavy (#27), dashboard/family drained, leaving **analysis** the least-recent
  category with a genuinely-unstarted, fully-offline item: **#16**. **Backlog:** 1 open `daily/*` PR
  (#48) before this run — well under the 5 threshold.

### 2026-07-16 — analysis — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/52
- Source: roadmap:#15
- Summary: Roadmap **#15 (P3·M·analysis)** — **contradiction / mind-change finder**, builder slice
  (dashboard viz deferred, mirroring #14/#16/#17). New `analysis/contradictions.py`, a pure/offline
  builder in the `entity_graph`/`calhoun_isms` mould: reads `entities.json`'s frequent people/orgs +
  the corpus bodies, scores Dad's **stance toward each subject over time** via a small transparent
  polarity lexicon (positive − negative words on word boundaries, per sentence naming the subject),
  and emits gitignored `contradictions.json` — subjects whose mean stance **reversed sign** between
  his earlier vs. later writing, each with representative early/late quotes + `warmed`/`cooled`
  direction, sorted by swing. `run()` + `python -m analysis.contradictions` CLI (`--dry-run`,
  `--min-mentions`, `--min-observations`, `--min-delta`, `--max-sentence-words`, `--no-exclude`) +
  `make contradictions` + architecture note. **§8.5 deepen** fixed three quality bugs the first
  smoke run exposed: (1) **case-sensitive** proper-noun matching (so "Jack" ≠ the verb in "jack up
  the stimulus"); (2) a **word-band** on stance sentences (≤45 words) so the corpus's glued run-ons
  don't become bloated quotes; (3) **case-insensitive alias dedup** ("COVID"/"Covid" → one row).
  **TDD'd:** +25 tests (`tests/test_contradictions.py`). **Offline/unattended-safe:** stdlib only,
  no conductor/network/LLM; builds only on data already on `main` (does **not** depend on the
  unmerged #50 entity-stance PR). **Licensing:** artifact embeds body excerpts → gitignored
  (regenerate on demand), same posture as `calhoun_isms.json`/`reading_room.json`. **Verification:**
  `make verify` green (**592 passed**, up from 567; ruff clean; dashboard builds); real-corpus smoke
  (offline) → **2 clean, defensible flips** (Covid *warmed*, Tesla *cooled*) of 71 scanned subjects.
  **Resume/backlog:** §3 didn't resume — the 3 open `daily/*` PRs (#51 entity-network-viz, #50
  entity-stance, #48 structured-logging) are all `ready-for-review`, not `in-progress`; under the
  5-PR cap so work proceeded. **Cold-path pick:** `plans/ready/` holds only 0008 (owner-interactive
  QLoRA/paid-judge/sibling-repo `models.yaml`/decide — not unattended-safe); no user pins. Verified
  the more-stale categories are drained/blocked: family (06-03) fully drained (`reading_room`/
  `year_in_review`/`anthology` + On-This-Day auto-send all shipped), training's only item #27 is
  conductor/compute-heavy, docs #28 shipped, infra #1–7 shipped, scraper #10's remaining slices are
  blocked on a re-scrape (forbidden to commit regenerated data). That left **analysis #15** — a
  genuinely-unstarted (no `contradictions.py` existed), fully-offline, family-facing item in the
  established module pattern, fitting the roadmap's post-family "analytical-depth" emphasis.
  **Deferred (next slice):** dashboard tab + entity **alias merging** (Fed / the Federal Reserve /
  Jerome Powell still separate subjects, inherited from #14's builder).

### 2026-07-21 — dashboard — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/57
- Source: roadmap:#13 (deferred dashboard viz)
- Summary: Roadmap **#13 (P2·M·analysis)** deferred **viz slice** — a new **Intellectual Arc**
  dashboard tab surfacing the already-merged `analysis/intellectual_arc.py` builder (data layer
  shipped 2026-06-27). Until now its `intellectual_arc.json` (committed + **text-free**) sat on
  `main` with nothing rendering it. Thin offline dashboard layer over a committed builder — the
  exact analog of merged **#51** (network tab over `entity_graph`) / open **#56** (Calhoun-isms).
  New `renderIntellectualArc()` draws: the deterministic **narrative** + headline stats
  (span, dated pieces, first→last dominant theme, most-grown/most-declined); a **per-year stacked
  theme-composition** bar chart (segments reuse the shared `clusterColor()` palette so a theme
  reads the same as on Theme Map / Timeline; partial in-progress years dimmed & flagged); and
  **year-over-year shift cards** (rising / fading / emergent + any lead-theme change). Wired
  through `build_dashboard`'s `/*__INTELLECTUAL_ARC_DATA__*/` placeholder with an empty-arc stub
  (CI / fresh clones show a `make intellectual-arc` prompt). Because the artifact is **committed +
  text-free** (theme labels/shares + a deterministic narrative — no body excerpts), the tab renders
  **real data on merge**, unlike the git-ignored calhoun_isms/reading_room tabs — **no data artifact
  committed** (the build output `index.html` stays git-ignored). Also added desktop `nav {
  flex-wrap: wrap }` — the 13th tab overflowed the centered flex row (same fix as #56, but
  independently, since #56 is unmerged). **§8.5 deepen:** legend **click-to-trace** — clicking a
  theme rings its band (`box-shadow` inset) across every year and dims the rest; re-click clears
  (mirrors the Reading Room theme filter). **TDD'd:** +11 tests
  (`tests/test_dashboard_intellectual_arc.py`) — placeholder/empty-stub wiring, nav tab + dispatch,
  narrative/by_year/shifts rendering, `clusterColor` reuse, legend-highlight, and a nav flex-wrap
  guard. **Verification:** `make verify` green (**643 passed**, up from 632; ruff clean; dashboard
  builds) + a real-corpus headless browser pass (Playwright, local — build artifact git-ignored):
  desktop & phone both render the narrative + 35 theme segments with **no h-overflow and a clean
  console**, and the legend click dims 29/35 while ringing the selected theme's 6 year-segments,
  clearing back to 35 on re-click. Also **documented** the previously-undocumented
  `intellectual_arc.py` builder + the new tab in `architecture.md`. **Cold-path pick:** hot-path
  drained (only 0008 remains — 26c/26d/26e/26f all owner-interactive compute / paid / sibling-repo
  `models.yaml`); no user pins. The staler categories are drained/blocked: **family** (last 06-03)
  fully drained (#21/#23/#24 shipped), **docs** (06-25) drained (#28 shipped), **infra/ops** (07-07)
  drained (#7 structured-logging merged as #48 on 07-16, so #1–7 all shipped), **training** #26
  owner-blocked + #27 in flight (open #54), **scraper** #10 remaining slices blocked on a re-scrape
  (forbidden to commit regenerated data). That left the two genuinely-orphaned analysis builders
  with no merged dashboard viz — `intellectual_arc` **#13 (P2)** and `contradictions` **#15 (P3)**
  (calhoun_isms #16 / entity_stance #17 already have viz in flight on #56 / #53). Per §5b
  "highest-priority not-yet-started," **#13 (P2) wins over #15 (P3)** — and it's the higher
  family/emotional payoff (the sweep of Dad's focus over 7 years, Fed/Financial → Tariffs/Crypto).
  **Backlog:** 4 open `daily/*` PRs (#56/#55/#54/#53) before this run — under 5; §3 didn't resume
  (all `ready-for-review`, not `in-progress`). **Deferred (in PR):** deep-link a theme segment to
  the Theme Map filtered to that cluster; a small `contradictions` #15 tab as the last orphaned
  builder.

### 2026-08-01 — dashboard — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/60
- Source: roadmap:#15 (deferred dashboard viz) + red-main regression fix
- Summary: **Fixed red `main`** first, then shipped the last orphaned analysis-builder viz.
  **(1) Regression fix:** a prior merge (PR #56, calhoun-isms tab) dropped the
  `CALHOUN_ISMS_DATA` const, the `/*__CALHOUN_ISMS_DATA__*/` `build_dashboard` placeholder, and its
  empty-default — so `renderCalhounIsms()` referenced an **undefined global** and **4
  `test_dashboard_calhoun_isms.py` tests were failing on `main`** (`make verify` red). Restored the
  three lines → main green (**718 passed**, was 4 failed / 714 passed). Confirmed live: clicking the
  Calhoun-isms tab renders real data with **0 console errors** (was a `ReferenceError`).
  **(2) Feature (roadmap #15 deferred viz):** every analysis builder had a dashboard tab except
  `contradictions.py` (merged #52). Added a **Second Thoughts** tab surfacing its mind-change
  finder — warmed/cooled cards per reversed-stance subject pairing his earliest vs. latest take,
  each quote deep-linking into the Raw Corpus, plus a direction filter. Wired like the
  Calhoun-isms / Reading Room tabs (`/*__CONTRADICTIONS_DATA__*/` → git-ignored
  `contradictions.json` with a valid empty-default; empty-board build prompt on CI / fresh clones).
  **TDD'd:** +8 guard tests (`tests/test_dashboard_contradictions.py`) — including the const +
  placeholder assertions that *would have caught* the calhoun-isms regression. **Offline /
  unattended-safe:** no conductor/network/LLM; builds only on merged `main`, independent of the
  open #53 (stance viz) tab. **Verification:** `make verify` green (**726 passed**, ruff clean,
  dashboard builds); real-corpus `make contradictions` → 2 defensible flips (Covid *warmed* 43 obs,
  Tesla *cooled* 23 obs); headless-Chromium browser pass (build artifact git-ignored) desktop
  1280×900 + phone 375×812 → 2 cards / 4 quotes / Warmed+Cooled badges, direction filter works,
  **0 console errors, 0px h-overflow** (15-tab nav wraps via the existing `flex-wrap`). **Backlog:**
  3 open `daily/*` PRs (#53 + skip markers #58/#59) before this run — under 5; §3 didn't resume
  (#53 is `ready-for-review`, not `in-progress`). **Cold-path pick:** hot-path drained (only 0008
  remains — all owner-interactive compute / paid / sibling-repo); no user pins; staler categories
  drained/blocked (family/docs/infra shipped, training #26 owner-blocked + #27 merged #54, scraper
  #10 blocked on re-scrape, analysis #11 owner-gated-paid). **Note — stale base:** this run's
  starting branch (`daily/2026-07-23-skip`) predated the merges of #54–#57, so §1 was re-run against
  the real `origin/main`; the red-main regression was discovered there. **Deferred:** entity
  **alias-merge** (Fed / the Federal Reserve / Powell still separate) would sharpen this tab, the
  Network graph, and the stance viz together.

### 2026-08-03 — training — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/62
- Source: roadmap:#27
- Summary: Roadmap **#27 (P3·M·training)** — the embedding-model comparison harness, its
  **deferred "curated gold query set" slice**. The `analysis/embedding_compare.py` builder shipped
  (three #27 commits) but explicitly ships only a "deliberately small starter set" (5 queries) and
  its hand-authored `relevant_slugs` were **unchecked** — a typo'd / renamed slug silently scores 0
  in a live retrieval pass rather than erroring, and with no gold labels the harness's retrieval
  metrics (precision@k / recall@k / MRR) are all zero. This slice closes that gap **fully offline**:
  (1) new pure `validate_queries(queries, corpus_slugs)` (unknown slug, blank query, empty /
  duplicate labels, duplicate query text — 1-based messages); (2) a `load_corpus_slugs()` reading the
  committed **text-free** `data/manifest.json` + an offline `--check` CLI mode (runs *before* the
  conductor gate, so it works unattended on CI / a fresh clone with no candidate models and no
  conductor) + `make embedding-queries-check`; (3) **expanded the gold set 5 → 13 queries** across
  Dad's major beats (EU Hamiltonian, Buffett/value, Ant Group, GameStop, CPI-artifact, CHIPS Act,
  Fed funds rate, tariffs/recession, crypto, China Covid-data, Alibaba value-trap, Tesla/S&P 500,
  China Japanification), every `relevant_slug` mapped to a real manifest article. **§8.5 deepen:** a
  committed-set regression guard test (the checked-in gold set must stay valid against the checked-in
  manifest) + an architecture.md note on the `--check` guard. **TDD'd:** +14 tests
  (`tests/test_embedding_compare.py`, 40→54) — validator cases, the manifest loader, `--check` exit
  codes / offline behavior, and the committed-set guard. **Offline / unattended-safe:** no conductor,
  network, or LLM; the gold set is text-free (queries + public slugs), committed like
  `eval/questions.json`; the harness output `data/analysis/embedding_compare.json` (a regenerated
  artifact) is **not** touched. **Verification:** `make verify` green — **740 passed** (up from 726 on
  main; +14), ruff clean, dashboard builds; `make embedding-queries-check` → *"13 queries; every
  relevant_slug resolves to one of 176 corpus articles."* **Backlog:** 4 open `daily/*` PRs before this
  run (#61 anthology + #53 stance-viz + skip markers #58/#59) — under 5; §3 didn't resume (#61/#53 are
  `ready-for-review`, not `in-progress`). **Cold-path pick:** hot path drained (only 0008 remains —
  26c train / 26d live / 26e sibling-repo `models.yaml` / 26f decide, all owner-interactive); no user
  pins. **training** is the least-recently-worked category (last 2026-06-20, absent from the last 7
  runs) and #27 had a genuinely-unstarted, fully-offline deferred slice; #25 shipped (plan 0007), #26
  is owner-blocked. **Deferred:** the #27 dashboard viz, and semi-automating gold-label candidates
  from the committed theme/entity artifacts.

### 2026-08-04 — analysis — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/63
- Source: roadmap:#14
- Summary: Roadmap **#14 (analysis)** — the long-deferred **entity alias-merge** gap. The spaCy
  extractor emits many spellings for one subject (`the Federal Reserve` / `The Federal Reserve` /
  `Federal Reserve` / `Fed`; `Covid`/`COVID`; `Treasury`/`Treasurys`; `Powell`/`Jerome Powell`;
  `Ma`/`Jack Ma`), so downstream builders split a single subject across several nodes/trajectories.
  This slice adds one shared, transparent, owner-editable canonicalizer and wires it into **two**
  builders. (1) New pure/offline `analysis/entity_aliases.py`: `canonicalize(name)` whitespace-
  normalizes, strips a trailing possessive (straight **and** curly `'s` — the extractor only strips
  straight) + a single leading "the", then applies a curated corpus-specific ALIAS map (lowercased
  keys, every value a fixed point). (2) `entity_graph.py`: aliased default-on with `--no-aliases`
  off-switch + `aliases` meta param; `entity_nodes` collapses per-article by canonical id *before*
  global aggregation so `article_count` stays a true distinct-article count; exclude matches the
  canonical name. Regenerated `entity_graph.json`: 4 Fed nodes → 1 (69 articles, degree 28),
  201→192 edges. **§8.5 deepen:** extended the same seam to `entity_stance.py` — because it searches
  bodies for surface names, it searches with each *raw* name but groups results under the canonical
  id and de-dups sentences that name two variants (set union) so a sentence scores once; regenerated
  `entity_stance.json` (Fed variants → one 63-article trajectory). Architecture.md updated for both
  builders. **TDD'd:** +32 tests (`tests/test_entity_aliases.py`: strip/alias/possessive/passthrough
  + fixed-point & lowercase-key hygiene) plus alias-merge sections in `test_entity_graph.py` and
  `test_entity_stance.py`. **Offline / unattended-safe:** no conductor/network/LLM; both regenerated
  artifacts are text-free (names/years/scores only) and read committed `entities.json`. **Verification:**
  `make verify` green — **789 passed**, ruff clean, dashboard builds. **Backlog:** open `daily/*` PRs
  under 5; §3 didn't resume any in-progress PR. **Cold-path pick:** hot path drained, no user pins;
  **analysis** was the least-recently-worked viable category and #14's alias-merge was the most-deferred
  item (raised across #14/#15/#17 runs). **Deferred:** aliasing `contradictions`, and a dashboard viz
  for the stance trajectories (PR #53).

### 2026-08-05 — scraper — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/64
- Source: roadmap:#10
- Summary: Roadmap **#10 (P3·M·scraper)** — the explicitly-deferred **byline-normalization pass**
  (the #10 first slice, PR #45, shipped the metadata extractor but left byline cleanup as a future
  slice). `extract_metadata` collected raw byline variants but did **zero** cleanup — `byline` was
  just `variants[0]`, so a scraped page yielded messy authorship (`By George Calhoun`,
  `George Calhoun, Contributor`, or the glued author-class form `George CalhounContributor`). This
  slice adds one pure, offline `normalize_byline(name)` in `scraper/forbes_requests.py`: collapses
  whitespace, strips a leading `By`/`By:` prefix, and strips a trailing Forbes role suffix
  (`Contributor`/`Senior/Staff/Former/Guest Contributor`, comma-separated **or** glued). It's
  conservative — a clean name, or a non-`Contributor` role (`Jane Doe, Staff Writer`), passes
  through untouched. **§8.5 deepen:** `extract_metadata` now emits a **`bylines_normalized`** field
  (each raw variant normalized, empties dropped, deduped in first-seen order — the distinct clean
  authors) and picks the primary `byline` as its first entry, so an all-noise first variant
  (`Contributor` → `George Calhoun`) no longer wins; `byline_variants` stays **raw** for provenance.
  Docs updated (`scraper/README.md` table + `docs/architecture.md` scraper section). **TDD'd:** +20
  tests (`tests/test_forbes_metadata.py`, 26→46) — passthrough/prefix/role/glued/whitespace/empty,
  the metadata-wiring (normalized primary vs. raw variants), normalized-variant dedup + co-author
  order + drop-to-empty, and edge cases (trailing period, role-only, comma spacing, uppercase `By`,
  non-`Contributor` passthrough) + the shape guard. **Offline / unattended-safe:** pure stdlib
  string ops on an already-parsed tree; no conductor/network/LLM, **no re-scrape** (an extraction
  change — the corpus back-fills clean bylines on the next `make scrape`; no regenerated data
  committed). **Verification:** `make verify` green — **767 passed** (up from 747 on main; +20),
  ruff clean (tests/ + the touched `forbes_requests.py`), dashboard builds. **Backlog:** 4 open
  `daily/*` PRs before this run (#63 aliases + #53 stance-viz + skip markers #58/#59) — under 5; §3
  didn't resume (#63/#53 are `ready-for-review`, not `in-progress`). **Cold-path pick:** hot path
  drained (only 0008 remains — all owner-interactive compute/paid/sibling-repo); no user pins.
  Absent-from-last-7 categories (infra/family/docs) are all drained (roadmap #1–7, #21/#23/#24, #28
  shipped); of the remaining viable categories **scraper** is least-recently-worked (2026-07-08 vs
  analysis 08-04 / training 08-03 / dashboard 08-01), and #10 had a genuinely-unstarted,
  fully-offline slice that needs no re-scrape and no unmerged code. Chose it over "alias
  `contradictions`" (the other 08-04 deferral) because that depends on `analysis/entity_aliases.py`,
  which is only on the **unmerged** #63. **Deferred:** re-scrape/back-fill the corpus with the new
  fields, and surface `byline`/`section`/`canonical_url` in the manifest + dashboard.

### 2026-08-15 — scraper — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/77
- Source: roadmap:#8 (follow-up) — the root cause PR #76 deferred yesterday
- Summary: **The analysis pipeline was reading 199 articles for 176 real ones.**
  `data/manifest.json` carries 23 duplicate-slug entries — all `http://`/`https://` twins naming
  the **same raw file** — and both corpus walkers read that file once per entry, so **10.2% of the
  body text every builder analyzed was duplicated** (368,778 → 331,050 words). This is the repo's
  longest-standing known defect: **PR #18** (06-13) *found* it and closed it as "a separate
  owner-reviewed follow-up"; **PR #38** (07-01) corroborated it from outside; **PR #76** (08-14)
  proved it *corrupts output* (3 of Tesla's 23 observations were the same sentences counted twice),
  fixed one builder locally, and deferred the root: "the **root** duplicate-slug bug in
  `load_articles()` still inflates every other corpus-walking builder." New shared
  `analysis.utils.dedupe_manifest_entries()` (one entry per raw `file`, first-seen order) wired into
  `load_articles()` → **every** analysis builder is immune, with no per-builder de-dup.
  **§8.5 deepen:** found the *same defect* a second time in `training/prepare.py`, which walks the
  manifest directly — its train/held-out split was already safe (keyed by slug), but
  `finetune.jsonl`/`instruct.jsonl` are written **per manifest entry**, so 23 articles appeared
  **twice** in the fine-tune corpus, silently over-weighting them in any plan-0008 QLoRA run.
  **Mistake worth recording:** I first built a `dedupe_articles()` + `--fix` into `manifest_check.py`
  before discovering `scraper/manifest_dedup.py` (merged 08-13) already does all of it, better
  (query-string handling, `--backfill-hashes`, owner-gated `--in-place`) — I **reverted** that commit
  rather than ship a duplicate abstraction, and left the revert in the history deliberately. The
  lesson: `make <target>` and `.PHONY` are a faster inventory of existing tooling than `ls`.
  That tool stays owner-gated (report-only), which is *why* the readers needed their own defence.
  **TDD'd:** +14 tests (`test_analysis_utils.py` 8→19 covering the pure helper, the loader, date
  sort and absent files; `test_prepare.py` 12→15 driving the real `run()` over a tmp corpus), both
  proved **red-green** (fix reverted → 1 and 3 failures; restored → green). **Offline /
  unattended-safe:** stdlib only, no conductor/network/LLM, no re-scrape, **no data artifact
  committed**. **Verification:** `make verify` green — **833 passed** (vs **819** on `origin/main`,
  +14), ruff clean, dashboard builds; `make contradictions` on **`main`'s own builder** (no #76
  changes) now finds **4** flips of 71 scanned (was 2), with **Tesla at 20** — the exact number #76
  reached via its own builder-local de-dup, i.e. the root fix subsumes it. **Stale artifacts, by
  design:** `themes.json`/`linguistics.json`/`entities.json` each still hold **199** `per_article`
  records; I did not regenerate them (large committed-data diff + `entity_graph`/`entity_stance`/
  `intellectual_arc` would cascade). They self-heal — the corpus fingerprint moves
  `5930793…` → `a5cc3a1…`, and `5930793…` is exactly the value recorded for the last `themes` run,
  so fingerprint-skip re-runs every module on the next weekly `make analyze`. **Backlog:** 1 open
  `daily/*` PR (#76) at start — well under 8; §3 didn't resume it (`ready-for-review`, not
  `in-progress`); `main` green. **Cold-path pick:** hot path holds only plan 0008
  (owner-interactive); no user pins; the roadmap is drained of unattended-safe unstarted items, so —
  as on 08-14 — I took the **most-deferred** item instead of strict rotation, and it happens to sit
  in **scraper**, the least-frequently-worked viable category in the last 7 runs (analysis ×3,
  dashboard ×2, scraper ×1, training ×1). **Deferred:** `make manifest-dedup ARGS="--apply
  --in-place --backfill-hashes"` to make the manifest itself *honest* (199 → 176, missing hashes →
  0) — owner-gated and no longer load-bearing for correctness. **NB for the owner (second ask):**
  `docs/corpus-ingest-spec` is **still unpushed/unmerged** and its 1401-line plan is not in
  `docs/plans/ready/`, so §4 cannot see it; that is almost certainly higher value than anything
  left on the current roadmap.

### 2026-08-18 — family — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/81
- Source: roadmap:#21 (defect in the shipped Reading Room) — duplicate-slug fallout #77/#80 didn't reach
- Summary: **The Reading Room's "Newer ←" button re-opened the article you were already on.**
  `build_reading_room()` emits one entry per input record and chains them with
  `prev_slug`/`next_slug`; the manifest's 23 `http`/`https` twins reach it through `themes.json`,
  so the same article sat **twice in a row** in the reading order and its neighbour link pointed at
  **its own slug**. The dashboard resolves those links through `bySlug[slug]` — a map that *cannot*
  hold a slug twice — so the click re-opened the current article. Measured on the real corpus,
  regenerating **both sides from the same `themes.json`** (not trusting the stale file on disk):
  index rows **197 → 175**, duplicate rows **22 → 0**, self-referential links **44 → 0**, and the
  "Newer" walk **7 → 175 of 175** articles. **No article lost or gained** — only duplicate rows
  removed. This is the **fifth** reader carrying this defect; PR #80 audited for a fifth and
  concluded there wasn't one, because it checked direct *manifest* readers and `reading_room.py` is
  a **second-order** reader (it loads `themes.json`'s `.articles`, a derived artifact, and never
  touches the manifest). **TDD'd:** +7 tests, six red first for the right reason; the
  first-seen-wins tie-break was **proved non-vacuous** by implementing last-wins and watching it
  fail. **§8.5 deepen:** (1) probed every other second-order reader empirically — ran each builder
  on the real input vs a deduped copy and diffed: `anthology.corpus_span`/`signature_pieces`,
  `year_in_review.articles_for_year`/`top_themes` and `intellectual_arc.arc_by_year` are **all
  affected** (the 2022 digest counts **34** columns for **28**). But those are *count skew from a
  stale derived input*, not broken structures, so the fix is regenerating `themes.json`, **not**
  deduping at each reader — deduping there would hide the staleness. I **verified** the self-heal
  rather than inheriting the claim: `load_articles()` now returns **176**, and the corpus fingerprint
  is `a5cc3a1be358` vs the `593079338772` recorded by themes/linguistic/entities/predictions/
  semantic_search/psychoprofile, so all six **re-run** on the next `make analyze`. The Reading Room
  needed the builder fix anyway: a slug-keyed chain is a *structural* invariant, not a count.
  (2) Found a second, unrelated defect while confirming that regeneration path: **`make reading-room`
  did not exist.** It is documented in the README (3× with ARGS examples), in the module docstring,
  in `.gitignore`, and — worst — in the **dashboard's own empty state**, which tells the family
  "Run `make reading-room` then `make dashboard`". Doing that printed `No rule to make target`.
  `make voice-style` was missing the same way (README + `voice_eval`'s docstring; the capability
  existed as `--style-only`). Added both, and guarded the class with a test that pins every `make`
  target documented **in a code context** to a real rule — two prose false positives ("columnists
  make predictions") drove the extractor to read only fenced blocks / backticks / `<code>`.
  `make voice-style` reproduces D15's published numbers exactly (fine-tune TTR 0.352 vs real 0.704).
  **Offline / unattended-safe:** stdlib only, no conductor/network/LLM, no re-scrape, **no data
  artifact committed** (`reading_room.json` is git-ignored; I deleted the `voice_style.*` files my
  own verification run produced). **Verification:** `make verify` green — **891 passed** vs **852**
  on `origin/main`, ruff clean, dashboard builds. **Backlog:** 2 open `daily/*` PRs (#78, #80) at
  start — well under 8; §3 didn't resume either (both `ready-for-review`); `main` green.
  **Hot path:** plan **0008 is finished** — 26a–26f all shipped and D15 records the 26f verdict —
  but it still sits in `plans/ready/`, so §4 has picked it up and discarded it every run since
  06-24. I left the file where it is rather than move it in an unrelated PR; **the owner should move
  `docs/plans/ready/0008-geo-llm-finetune.md` to `docs/plans/done/`** to free the hot path.
  **NB (fourth ask):** the corpus-ingest work (PR **#79**) still has no plan in `docs/plans/ready/`,
  so §4 still can't see it; it remains higher value than anything left on the roadmap.

### 2026-08-20 — docs — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/83
- Source: roadmap:#28 follow-up (docs — least-recently-worked category, last touched 2026-06-25)
- Summary: **`docs/architecture.md` had stopped being true, and nothing could tell.** `docs/INDEX.md`
  sends every session to it as *"the repo map — read this before touching any module"*, but **11 of
  the 27 modules in `analysis/` had no entry** (`adjudicate` `conductor` `delivery` `geo_baseline`
  `geo_llm_status` `rag_eval` `reading_room` `verdict_backfill` `voice_eval` `voice_trials`
  `year_in_review`) — a **41% miss rate**. Every one shipped through this agent, and **every one has
  a test file**: the test gate caught them because a test gate *exists*; the doc gate was convention.
  So this PR does both halves — the guard, then the entries. **The guard's strictness is the design
  decision:** it requires the module's own filename in a code span (`` `foo.py` ``/`` `analysis/foo.py` ``),
  not any mention of its stem. A looser stem rule scored 20/27 "documented" and was **vacuous** —
  `reading_room` matched only `` `reading_room.json` `` (an artifact reference, not a description of
  the builder), and `rag_eval`/`voice_eval` matched single passing mentions inside sentences about a
  *different* module. **TDD'd:** +47 tests, **red first on all 11** for the right reason, and the
  helper has 12 unit tests of its own (accepts bare/package-qualified/embedded filenames; rejects
  artifact-only mentions, unbackticked prose, and a suffix collision — `graph.py` must not match
  `` `entity_graph.py` ``). **Proved non-vacuous** by reverting: dropped the `year_in_review.py`
  anchor → 1 failure; deleted the `reading-room:` target → 2 failures; restored → 47 pass.
  **§8.5 deepen found a real user-facing bug.** The second guard checks the reverse direction — every
  `` `make <target>` `` written in a code span must exist in the `Makefile` — and caught **two
  targets that were documented but never existed**. (1) **`make reading-room` did not exist**, yet
  it is what `dashboard/template.html` tells *the family* to run when the Reading Room tab is empty
  ("Run `make reading-room` then `make dashboard`"), and README documents it three times with
  `ARGS`. Clicking the tab and following its own instructions gave `No rule to make target`. (2)
  `make voice-style` likewise absent; README promises it as the *"offline + free, safe to run
  unattended"* path. Verified in source that `--style-only` **returns before the `require_conductor`
  gate** (`voice_eval.py:495` vs `:498`), so the claim is accurate and only the target was missing —
  added it as its own target so staying free isn't a flag you have to remember. Both new targets
  **run for real**, not just parse: `make reading-room ARGS="--dry-run"` → *"197 readable articles
  across 9 themes"*; `make voice-style` → wrote the style report. Also **corrected the dashboard tab
  list, "Nine tabs" → sixteen** (the doc had missed Network, Stance, Intellectual Arc, Calhoun-isms,
  Second Thoughts, Reading Room and Geo-LLM), and taught the convention in
  `runbooks/adding-an-analysis-module.md` + its checklist, so the next module complies by
  construction rather than by remembering. **Every claim written into the doc was checked against
  source, not inferred** — the conductor gate in all four owner-gated CLIs, `--style-only`,
  `--report`, `--year`'s "latest *complete* year" default, `eval/questions.json`, and the fact that
  `geo_llm_status` is called **directly by `viz/build_dashboard.py:69`** rather than from a `make`
  target. **Verification:** `make verify` **exit 0** — ruff clean, **899 passed**, dashboard builds;
  a clean worktree off `origin/main` collects **852** (851 passed + 1 environment-skip that passes
  in-repo), so **+47 is exactly the tests added** — `test_docs_coverage.py` collects 47. **No data artifact
  committed** — `make voice-style` wrote an ungitignored `voice_style.json`/`.md`; both deleted, tree
  left with only the three untracked paths that predated the run. **Backlog:** 4 open `daily/*` PRs
  (#78, #80, #81, #82) at start, under 8; §3 resumed nothing (all four `ready-for-review`); `main`
  green. **Cold-path pick:** `plans/ready/` is **empty** (0008 was retired on 08-19), no user pins,
  and **docs** is absent from the entire last-7 rotation. **NB (sixth ask):** the corpus-ingest work
  (PR **#79**) still has no plan in `docs/plans/ready/`; the directory is empty, so a plan dropped
  there is tomorrow's hot path uncontested. **Noticed, not fixed (out of scope):** `reading_room.py`
  reports **197** articles where the deduped corpus has **176** — it walks the manifest directly
  rather than through `dedupe_manifest_entries()`, the same defect class as #77/#80.

### 2026-08-21 — training — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/84
- Source: roadmap:#27 (training — the only category absent from the last 7 runs)
- Summary: **The module whose entire job is to stop us changing the pinned embedder on vibes was
  itself declaring winners on noise.** `analysis/embedding_compare.py` crowned `best_mrr_model` by
  a bare argmax over MRR — no margin, no per-query detail, no significance. On a 13-query gold set
  MRR moves in coarse steps: one query slipping rank 2→3 shifts it by `(1/2−1/3)/13 ≈ 0.013`, and
  the last real run (`data/analysis/embedding_compare.json`, 2026-07-18) separated the two models
  by **0.027** — roughly two rank slots — and printed a winner. Decision **D2** pins the embedder
  because cosine similarity is only meaningful inside one vector space, so a bogus winner here
  would invalidate Semantic Search, Ask Dad retrieval and On This Day at once. Added
  `per_query_metrics()` (per-query reciprocal rank + exact `first_relevant_rank`, so a reviewer can
  see *which* query moved), `paired_comparison()` (wins/losses/ties + mean delta + an **exact
  two-sided binomial sign test**, pairing only queries both models scored), and a `_verdict()` that
  requires **both** `mean_delta > 0` **and** `p <= alpha` before naming a winner — otherwise
  `inconclusive`, with a plain-English reason. Leading on MRR is no longer sufficient.
  **§8.5 deepen:** the sharper finding is that the July run **could not have produced a significant
  result under any outcome** — five paired queries bottom out at `p = 0.0625`, so even a unanimous
  5–0 sweep misses `alpha = 0.05`. New `gold_set_power()` computes that floor and the number of
  labelled queries needed to clear it, wired into the *offline* `make embedding-queries-check` — so
  "your gold set is too small to decide anything" arrives **before** a live pass embeds the whole
  corpus once per candidate model, not after. +37 tests (852 → 889); `test_embedding_compare.py`
  54 → 91. Non-vacuousness proven by three reverts (3/1/0 failures) — the third revert exposed the
  `n == 0` guard in `_sign_test_p` as dead code (`min(1.0, 2*1/1)` already yields 1.0); deleted
  rather than kept and covered. All math stays pure behind the injected `embed(model_id, texts)`
  seam, mirroring `rag_eval`/`voice_eval`; no model was downloaded and no live pass was run.
  Deferred for the owner: the #27 dashboard viz (the report now carries everything it would need).

### 2026-08-22 — analysis — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/85
- Source: roadmap:analysis (the category absent from the last 7 runs; its listed items #11–#17 are all shipped)
- Summary: **The builder behind the dashboard's Linguistic Fingerprint was throwing away his
  sentences, and it was the only analysis module with no test file at all.**
  `analysis/linguistic.py` computes `sentence_count`, average sentence length, Flesch-Kincaid,
  Gunning Fog and the sentence-length histogram — every one of them downstream of
  `_split_sentences()`. Three defects, each measured on the real 176-article corpus:
  (1) **the histogram silently dropped its own tail** — bins were capped at 100 words and
  half-open (`[a, b)`) throughout, so every sentence at or beyond the last edge was counted in
  **no bin**; the committed `linguistics.json` summed to 17,474 against a `sentence_count` of
  17,528, losing precisely the **53 longest sentences (up to 286 words)** — the most distinctive
  part of a *fingerprint*. The final bucket is now open-ended (`bin_end: null`) and the counts
  form a complete partition. (2) **The splitter cut inside abbreviations** — `(?<=[.!?])\s+(?=[A-Z])`
  fires on any period before a capital, so `Ms. Lagarde`, `Prof. Calhoun`,
  `Federal Reserve Inc. Mark` and `Mont St. Michel` each became two "sentences" (**122 bad
  splits**). Guarded with a curated `ABBREVIATIONS` lexicon (same posture as `entity_aliases.py`)
  plus generic rules for single initials (`George W. Bush`) and dotted acronyms (`U.S.`, `J.P.`).
  (3) **§8.5 deepen — the sharpest find:** the orphan halves (`Ms.`, `Prof.`) fell under the
  `>10`-character floor and were **deleted outright** — and so were **81 genuine one-word
  sentences**: `Why?` `Perhaps.` `Wrong.` `Wow.` `Trust me.` Those are among the most
  characteristic things in the corpus, erased from an archive whose whole point is his voice.
  The floor is now "contains a letter" (a stray numeral is still rejected). Net on the corpus:
  **−132 spurious sentences, +206 words recovered**, mean sentence length 21.63 → 21.82, and the
  splitter now retains **331,049 of the corpus's 331,050 words**. Also stopped the chart lying:
  the overflow tick renders **`100+`**, not `100`. **TDD'd:** new `tests/test_linguistic.py`,
  **+23 tests (852 → 875)** — the module had **zero** dedicated coverage before today.
  Non-vacuousness proven by three reverts (**3 / 6 / 6** failures; restored → 21 green).
  **Verification:** `make verify` green (875 passed, ruff clean, dashboard builds) + a
  headless-Chromium pass on a locally-regenerated `linguistics.json`: 21 bars, x-axis tick
  `100+`, open bucket `(100, 53)`, **0 console errors, 0px h-overflow**. **No data artifact
  committed** — `linguistics.json` was regenerated only to drive the browser check and then
  **restored**, following PR #77's precedent; the corpus fingerprint re-runs the module on the
  next weekly `make analyze`. **Offline / unattended-safe:** stdlib only, no
  conductor/network/LLM, no re-scrape. **Backlog:** 6 open `daily/*` PRs at start
  (#78/#80/#81/#82/#83/#84) — under 8; §3 didn't resume (all `ready-for-review`, none
  `in-progress`); `main` green. **Deferred:** the corpus-level aggregates are still *unweighted
  means of per-article means*, so `avg_sentence_length` reports 21.92 where the corpus-weighted
  value is 21.06, and `avg_type_token_ratio` averages a length-sensitive ratio across articles
  spanning 266–3,296 words — defensible, but undocumented and worth a follow-up.

### 2026-08-23 — scraper — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/86
- Source: roadmap:scraper (the only category absent from the last 7 runs; #8–#10 all shipped, so
  this is a defect in the shipped discovery gate)
- Summary: **The front door of the archive was rejecting real articles, silently.**
  `scraper/utils.py`'s `is_article_url()` gates *every* discovery tier (Playwright, sitemap,
  Wayback CDX) before a URL is ever fetched, so a false reject there means an article never
  enters the corpus — no error, no log line. It filtered `/amp/` duplicate pages with a
  **substring** test, `"/amp" in path`, which also discards every article whose **slug begins
  with "amp"**: `ampere-…`, `amplify-…`, `ample-…`, `amplified-…`, `amped-…`, `amputating-…`
  were all **REJECTED**, while `amazon-…` and `why-ample-…` passed. That lands squarely on his
  beat — he runs a multi-part *Semiconductor Scoreboard* series and **Ampere Computing** is a
  server-silicon company; the corpus already uses `amplified` (11×), `amped` (5×), `amplifies`,
  `ample`, `amplify`, `amplifying`, `amputated`. The mirror bug: the test was
  **case-sensitive**, so a real `/AMP/` duplicate was *accepted* as a distinct article. Now
  matched as a whole path **segment**, case-insensitively. Second defect: `normalize_url()`
  preserved **host casing** — `HTTPS://WWW.Forbes.com/…` normalized to
  `https://WWW.Forbes.com/…`, a different string from the canonical one, which is exactly the
  mechanism that mints URL-variant twins in the manifest. Scheme and host are case-insensitive
  (RFC 3986 §3.1/§3.2.2) and are now lowercased; the **path keeps its case**, since that is what
  identifies the article. **§8.5 deepen — the sharpest find:** `make coverage-audit`, the tool
  whose whole job is reporting what the archive is missing, **cannot catch this class of bug**.
  Its "discovered" set comes from `discover_urls_from_wayback()`, which filters through the same
  `is_article_url()` — so a wrongly-rejected URL is absent from *both* sides of the comparison
  and the audit reports **100% coverage** while the article is genuinely gone. The safety net
  had the same hole as the thing it was checking; PR #38's live "100% coverage today" result was
  measured through it. Pinned with 4 interaction tests in `test_coverage_audit.py` and
  documented as a new **"The discovery gate"** section in `scraper/README.md`. **TDD'd:** +22
  tests (`test_scraper_utils.py` 14→32, `test_coverage_audit.py` 31→35); **852 → 874**.
  Non-vacuousness proven by revert: restoring the substring test fails **12** tests (9 gate + 3
  audit-interaction); restored → 67 green across both files; the RED commit stands in history at
  **11 failing**. **No data churn:** `normalize_url` rewrites **0 of the 199** committed manifest
  URLs and is idempotent over all of them; the 2 genuine `/amp/` rows are still correctly
  rejected. **Measured non-finding (deliberately not changed):** `known_urls()` compares raw URL
  strings while `upsert_article()` matches on slug — two notions of identity in one loop — but
  against the real manifest that costs **0 redundant re-fetches** (all 174 canonical article keys
  already resolve to a clean `https://www` entry), so I left it alone rather than churn the
  scrape loop for no payoff. **Offline / unattended-safe:** stdlib string/URL ops only, no
  conductor/network/LLM, **no re-scrape and no data artifact committed** — the gate fix changes
  what *future* discovery accepts. **Verification:** `make verify` green — **874 passed** (vs 852
  on `origin/main`, +22), ruff clean, dashboard builds. **Backlog:** 7 open `daily/*` PRs at start
  (#78/#80/#81/#82/#83/#84/#85) — under 8, but one short of the stand-down threshold, so the
  owner should merge or close some soon; §3 didn't resume (all 7 are `ready-for-review`, none
  `in-progress`); `main` green. **Deferred:** canonicalizing scheme/`www.` in `normalize_url`
  (would make `known_urls()` variant-proof, but rewrites manifest URLs — owner-gated, and
  `manifest_dedup` already repairs the existing twins); and `is_article_url` is still
  case-sensitive on the **author path** itself (`/sites/GeorgeCalhoun/` would be rejected).

### 2026-09-05 — ingest — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/87
- Source: roadmap:#32
- Summary: **The backlog broke.** Between 08-27 and today the owner merged **six** PRs (#77–#81
  plus his own `feat/corpus-ingest-thin-slice` **#79**), so the three-day stand-down is over: **5**
  open `daily/*` PRs (#82–#86), well under the §2 threshold, `main` green, and §3 had nothing to
  resume (all five are `ready-for-review`, none `in-progress`). The un-drafting note from 08-27
  appears to have been acted on — that is what unblocked the queue.
  **#79 also created a brand-new roadmap category, `ingest` (Corpus II)**, which no daily run has
  ever worked, making it unambiguously the least-recently-worked category — no need for the
  "most-deferred item" tie-break the last four cold-path runs had to fall back on. #29–31 are done,
  so the first unstarted item is **#32 (P2·S·ingest) — the `.eml`/`.mbox` handler**, which the
  design spec puts in the **core stdlib-only** tier and names as the canonical case of the
  load-bearing "one source yields many documents" rule.
  New `ingest/handlers/mail.py`: one document per message, `Subject`→title, `Date`→exact ISO date,
  `modality: email`, `authorship: mixed` once a thread has more than one sender, `text/plain`
  preferred over HTML, and a pure `strip_quoted_reply()`. **That stripper is the point of the
  slice** — without it a 12-reply thread hands the same sentence to themes/embeddings/entity-graph
  twelve times, the exact duplicate-counting defect PR #77 spent a day removing from the *manifest*
  side. It truncates at an `On … wrote:` attribution, an `-----Original Message-----` block or a
  `--` signature, then drops `>` lines. **§8.5 deepen:** the one genuine bug found after the first
  green — **Gmail hard-wraps long attributions**, so `wrote:` lands a line or two below the `On`,
  and a single-line regex left a dangling `Will Calhoun <will@example.com>` in the body; the
  matcher now joins up to two continuation lines (proved red→green). Plus guard tests for RFC-2047
  encoded subjects, quoted-printable/base64/iso-8859-1 decoding, the private-by-default provenance
  block (email is the most sensitive modality in the corpus), and the **queue integration seam** —
  an `.eml` in `data/inbox/` now counts as `staged`, not `skipped`.
  **TDD'd:** +37 tests (`tests/test_ingest_mail.py`), the first 25 proved red (all
  `UnsupportedFormat`) before any handler existed. **Offline / unattended-safe:** stdlib `email` +
  `mailbox` only — no conductor, network, LLM, or new dependency; every fixture is synthetic, so
  **no real family mail enters git** (the spec's testing rule). No data artifact committed.
  **Verification:** `make verify` green — **1029 passed**, ruff clean, dashboard builds. Baseline
  measured, not assumed: a clean `origin/main` worktree collects **992** (991 passed + 1
  environment-skip), so the delta is exactly the **+37** added here. The wrapped-attribution fix
  was proved **red→green** (reverted to the single-line regex → that one test fails; restored → 37
  pass). **Deferred:** `.docx` (#33) is the next isolated handler PR; the one-time
  provenance data migration flagged in #29 is still pending and still owner-gated.

### 2026-09-07 — family — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/89
- Source: roadmap:family (least-recently-worked category; #22–#24 all shipped, so a defect in one)
- Summary: **The annual keepsake headlined calls the archive had already judged wrong.**
  `year_in_review.notable_predictions()` ranked "Notable calls" by `confidence_language`
  alone — `certain` > `confident` > `hedged` — and never consulted a verdict, even though
  `adjudicate.effective_verdict()` (precedence `human > evidence > llm > status`) has shipped
  for months and the Track Record tab renders it. Measured on the real 611-prediction corpus:
  the **2023** digest opened on *two* `wrong` calls with two more unjudged (4 of 6 not
  vindicated); **2025**, the default year, opened on *"There is no deflation in the Chinese
  economy, and there will be no deflation in the future"* — `wrong`; **2024** included an
  `unfalsifiable` claim, which is not a call at all. Each was labelled only with its
  confidence ("Certain"), so the verdict was silently dropped and a losing call read as a
  highlight. Now ranked by effective verdict (vindicated → mixed → wrong → unfalsifiable →
  pending) with conviction breaking ties *within* a tier, so unfalsifiable and not-yet-judged
  claims sink below real calls without being censored. **Losing calls are ranked down, not
  hidden** — that was the design call: the project's ethos is the falsifiable-prediction
  audit, so every call now renders its verdict, and the section opens with the year's *whole*
  adjudicated record (2023: "Of the 46 calls from 2023 the archive has since ruled on, 7 came
  good, 24 landed partly and 15 went the other way") rather than letting the six shown imply
  the story. `"pending"` renders as **"Not yet judged"** — a family reader should not have to
  guess it doesn't mean "wrong". **Reused, not reinvented:** the verdict resolves through
  `adjudicate.effective_verdict`, so a human ruling from `make adjudicate` outranks the
  advisory LLM one here for free (pinned by a test). **TDD'd:** +20 tests (24 → 44 in
  `tests/test_year_in_review.py`), proved red first. Because `verdict_tally` was a *new*
  symbol its tests could only fail as ImportError, so the assertions were additionally
  **mutation-tested** to prove they bite: dropping `{verdict}` from the HTML item fails 3
  tests; letting the tally count unadjudicated calls fails 2; reverting the ranking key to
  conviction-only fails the 2 real-corpus guards, which name the actual 2023 egg-problem call.
  Those guards run against the shipped `predictions.json` (skipping if absent) and assert
  invariants — verdict ranks non-decreasing, no year leading on `wrong` when better calls
  exist, tally matching an independent count — not frozen numbers, so re-adjudication won't
  make them brittle. **Considered and rejected:** normalizing claim text for near-duplicate
  dedupe. Measured first — 43 duplicate groups exist, 5 would evade the current exact-string
  dedupe, but **0** are reachable in a rendered digest (they sit inside a single article,
  which `max_per_article=1` already caps) and no year 2018–2026 renders a repeat. Not worth
  code for a case that can't happen. **Checked, not broken:** `delivery.latest_email_payload()`
  globs `on_this_day_*.html`, so year-in-review files sharing `data/cron/emails/` cannot be
  drafted as the weekly note. **Offline / unattended-safe:** no conductor, network, LLM or new
  dependency; **no data artifact committed** (the dirty `data/` files from the weekly cron were
  left alone). **Verification:** `make verify` green — ruff clean, **1012 passed**, dashboard
  builds. Baseline measured, not assumed: a clean `origin/main` worktree collects **992**
  (991 passed + 1 environment skip), so the delta is exactly the **+20** added here.
  **Backlog:** 7 open `daily/*` PRs (#82–#88) at start — under 8; §3 resumed none (all
  `ready-for-review`); `main` green. **Trap worth recording:** this repo lives on an external
  volume, and after rewriting a module in place `pytest` silently ran a **stale `__pycache__`
  `.pyc`** — two tests "failed" against source that was already correct, and the restored file
  kept reporting the mutant's numbers. Clear `__pycache__` before trusting any red→green proof
  here. **Deferred:** (1) there is **no delivery path** for this email — the docstring says
  delivery is "human-in-the-loop via the existing Gmail-MCP draft path", but
  `make send-on-this-day` only ever picks up `on_this_day_*.html`, so the year-in-review can be
  rendered and never drafted; a `send-year-in-review` target is a small follow-up. (2) 2025's
  six vindicated calls include two that restate the same recession point in different words
  from different articles — beyond exact-string dedupe, needs semantic similarity, a judgment
  call not a bugfix. (3) `docs/roadmap.md` is **stale**: #23 and #24 are both shipped
  (`analysis/year_in_review.py`, `analysis/anthology.py`) but neither is marked done, which
  cost this run real time in §5b — the roadmap is human-curated, so the owner has to make that
  edit. **NB:** `docs/plans/ready/0008-geo-llm-finetune.md` is **finished** (D15 records the
  verdict) but still sits in `plans/ready/`, so §4 picks it up and discards it every run — the
  **sixth** ask that the owner move it to `plans/done/` to free the hot path.

### 2026-09-08 — training — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/91
- Source: plan:ready/0009 (steps 1 and 3; step 2 turned out to be already shipped)
- Summary: **Two-thirds of the corpus never reached the fine-tune.** `build_instruct_record`
  emitted one record per article — completion = the entire body — against `max_seq_len=1024`,
  so mlx-lm truncated **172/172** records and the model only ever saw article *openings*:
  epigraphs, datelines, thesis paragraphs, never a conclusion or a sustained argument. The
  repo's own `make finetune-preflight` has reported this since it was built, but it exits 0 by
  design, so nothing blocked and **D15 was written without acting on it**. Measured here on the
  real corpus: **33.2% of tokens survived truncation; now 100.0%.** `train.jsonl`/`heldout.jsonl`
  are now **passage-level** (674 records: 544 train + 130 held-out) while the *partition* stays
  **article-level**, which is the trap the design called out — chunking is exactly what breaks a
  slug-keyed split, so an article's chunks all land on one side or the eval leaks. Preflight goes
  **FAIL → PASS** on all three checks. **D15's verdict is not touched; it is now re-testable on
  data that fits.** Task shape is varied per passage (continue-passage 227 / respond-to-claim 223
  / write-on-topic 224) and recorded on each record so step 4's eval can slice by it; the mlx
  staging strips that key so the trainer sees plain chat turns. **What chunking surfaced:**
  full coverage reached his Forbes **footer** for the first time — the two-part author bio
  (in 88 and 80 articles), the contact line (87), the book blurb (29), and Forbes' own
  *comment-policy* text the scraper had swept up. Identical text in both splits is also
  leakage, and the preflight caught **4 leaked records** the moment coverage went to 100%. The
  threshold was measured, not guessed: genuine cross-article reuse tops out at **2** articles
  while every footer paragraph sits at **23–88**, so "verbatim in ≥3 articles" lands exactly on
  the boilerplate — 18 paragraphs, stripped from the *passage records only* (`instruct.jsonl`
  and `finetune.jsonl` stay a faithful copy of the corpus, and the dashboard's `n_examples`
  and `sample_pair` read those). **Bug found in a shared util:** `analysis.utils.chunk_text`
  never terminates when asked for chunks smaller than its 800-char default overlap — the cursor
  walks backwards each iteration. No shipped caller hit it (all use the 3000-token default), but
  plan 0010's `.epub`/`.pdf` ingest chunks the same way. Fixed by capping overlap at half a
  chunk; existing callers are bit-for-bit unaffected. **TDD'd:** +42 tests, each proved red
  first; because the new symbols could only fail as ImportError, six assertions were additionally
  **mutation-tested** — dropping the system/user budget reservation, removing the
  single-sentence fallback, un-offsetting the shape rotation, chunking without paragraph
  awareness, never flushing on budget, and reverting the `chunk_text` cap each fail the
  intended test and only that test. **Verification:** `make verify` green — ruff clean,
  **1254 passed**, dashboard builds; a clean `origin/main` worktree collects 1211+1 skip, so the
  delta is exactly the **+42** added here. **No data artifact committed** — `data/training/**`
  is gitignored and stays that way; the dirty `data/` files from the weekly cron were left alone.
  **Deferred:** (1) **step 4 is the owner's** — retrain + `make voice-eval` vs D15's baseline
  needs local GPU hours and a paid T3 judge, so plan 0009 stays in `plans/ready/` with a status
  block at the top recording steps 1–3 done, precisely so a future run doesn't redo them (the
  trap that made 0008 get picked up and discarded six times). (2) 84 of 674 records end on a
  section **heading**, because headings are their own unpunctuated paragraph — structurally
  correct, mildly odd as a training target; a heading-aware packer is step-4 tuning, not a
  bugfix. (3) The one remaining half of plan step 2 — calling `--strict` from the training path
  so a truncating dataset can never be trained on silently — is a small `make` wiring left
  undone. **Stale plan text worth knowing:** 0009 asks for a `--strict` flag that already
  shipped, tested, months ago.

### 2026-09-09 — infra — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/92
- Source: plan:ready/0010 (all 6 steps; plan moved to `plans/done/`)
- Summary: **`.epub` handler — one ebook is worth the entire 204-article corpus.** Stdlib
  only (`zipfile` + `xml.etree` + `html.parser`), so the zero-dependency core is intact and
  CI needs no install; the 2026-08-13 design had assigned `.epub` to an opt-in extra, and
  that extra is still not needed. Reading order comes from the **spine**, proved against a
  ZIP whose entries are deliberately shuffled — the failure mode here is silent, a book read
  out of order looks fine and is worthless. Measured on a synthetic 770 KB, 24-spine-item
  book: **20 chapters / 144,040 words / 1,220 paragraphs recovered, 4 non-prose items
  dropped.** **Two bugs the tests found, not the plan:** (1) `<head><title>` text was being
  emitted into the body, so every chapter began with its own title twice — caught by the
  step-3 RED output, not by a test I set out to write; (2) confidence was computed as
  `0.8 if warnings else 1.0`, and since *every* real book drops front matter, **every
  well-formed book scored 0.8** — a number that can't distinguish a clean book from a
  damaged one is worse than no number, so confidence now scores only what could not be
  *recovered* (missing title/author/spine item), while correct drops are reported and not
  scored. **`analysis.utils.clean_text` could not be reused as the plan directed** — it
  collapses `\s+` to single spaces, which flattens paragraph structure, and paragraphs are
  exactly what plan 0009's passage records are cut on. Applied per paragraph instead, so the
  shared cleaner is still the only cleaner. **Found while verifying:** `ingest/` has been
  **unlinted since its first commit** — `make verify`'s `LINT_PATHS` never included it. The
  guard meant to prevent this (`tests/test_lint_scope.py`) hardcoded its package list, so a
  package added after it was written could never trip it; it now **discovers** the packages,
  which fails red on `ingest` and passes once `LINT_PATHS` and the pre-commit regex include
  it. The widened gate immediately caught an E501 in this PR's own tests. **TDD'd:** +54
  tests, all proved red first except the step-2 parser assertions, which passed on arrival
  because step 1's integration tests had forced the parser to exist — those 12 assertions
  were therefore **mutation-tested** and every mutant is caught (dropping script/style
  suppression, the block-break insertion, per-paragraph cleaning, charref unescaping, the
  first-heading rule, the href-stem fallback, unparseable-date handling, the author check,
  the modality vocabulary, front-matter dropping, spine-position ordinals, and DRM
  detection). **DRM is detected and refused at zero confidence, never circumvented**; a
  corrupt ZIP, absent container, unparseable OPF and a spine item missing from the archive
  all refuse or warn instead of raising, so one bad file cannot kill an ingest run — proved
  end-to-end through `scan_inbox`. **Verification:** `make verify` exit 0 — ruff clean,
  **1308 passed**, dashboard builds; a clean `origin/main` worktree collects 1254, so the
  delta is exactly the **+54** added here. **Owner-run, not agent-run:** actually ingesting a
  book needs a purchased DRM-free file, so no real book was ingested and **no training claim
  is made** — per 0010's own sequencing note, the training payoff needs 0009 step 4 first.
  **Deviation from the plan:** step 6 asks for an `ingest/README.md` section, but no such
  file exists; the format table in `docs/architecture.md` was updated instead rather than
  creating a second doc that would duplicate it.

### 2026-09-10 — infra — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/93
- Source: plan:ready/0011 (step 1 of 6; plan stays in `ready/` for steps 2–6)
- Summary: **Built the console's door and proved it locked, before putting anything behind
  it.** Plan 0011 step 1 only — upload, review queue, job runner and scoreboard (steps 2–5)
  are deliberately *not* here; they are the parts that write files and start processes, and
  the plan makes tailnet-only listening a hard gate on them. **The gate is real, not
  theoretical:** `tailscale serve status --json` on this machine shows **three** live public
  Funnels — `:443→8501`, `:8443→8000`, `:10000→8502` — and `:8443→127.0.0.1:8000` is the
  family dashboard's own listener, the one `make share` publishes. So the console started on
  the default port would have been **internet-reachable behind one shared password**, with
  upload and job execution behind it. It now refuses: run with `DIGITAL_DAD_CONSOLE=1` on
  8000 and it exits 1 with a named reason (verified for real, not just in a test). It
  **fails closed** — Tailscale present but unreadable is a refusal, because an unanswered
  question about public exposure is not a yes; Tailscale *absent* is not a refusal, since
  there is no Funnel to be exposed by. There is deliberately **no override env var**: an
  escape hatch here is the whole vulnerability re-added for convenience. A check that only
  knew the dashboard's own port would have waved the console onto 8501, so the parser reads
  the whole `AllowFunnel` map (and `TCPForward`, not just HTTP proxies). **A leak the plan
  did not mention:** routing `/console` is not sufficient, because `console.html` is a plain
  file in the directory the Funnel publishes — the static handler served it 200 to any
  family-password holder. Found by writing the test, then fixed: with the console off, the
  page does not exist to GET *or* HEAD. **`bin/serve_dashboard.py` had zero tests before
  this** — the Basic-Auth gate protecting the public link had never been exercised, which is
  a poor foundation to add write routes to. It now has 33, driving a **real**
  `ThreadingHTTPServer` over a real socket (a unit test calling `_authed()` would prove
  nothing about whether the handler calls it) and a real subprocess against a fake
  `tailscale` script rather than a mocked `subprocess.run`. The route table lives in one
  place (`CONSOLE_ROUTES`) and the gate test *enumerates* it, so a route added by step 2–5
  cannot silently skip the auth assertions — the same discovery-over-hardcoding lesson as
  2026-09-09's `test_lint_scope`. **TDD'd:** all 33 proved red first (10/13, then 17/17).
  Two of the initial reds were **test** bugs, not production bugs, and are worth recording:
  one bound the real port 8000 and hit the *live* dashboard (`Address already in use`), the
  other assumed `probe_funnel(None)` skipped discovery when None means "auto-detect". Because
  the security claims are the whole point of the PR, the 9 load-bearing behaviors were
  additionally **mutation-tested — every mutant caught**: dispatching console routes before
  the auth gate, defaulting the console on, loosening the env check to any truthy value,
  un-withholding `console.html`, ignoring `AllowFunnel`, failing *open* on an unreadable
  Tailscale, skipping the port check, never consulting the gate at startup, and dropping
  `TCPForward`. **Live browser pass** (headless Chromium, the `verify-responsive` precedent):
  page renders, health check green, **no JS errors**; unauthenticated `/console` and
  `/console/api/health` both 401, authed both 200. **Verification:** `make verify` **exit 0**
  — ruff clean, **1287 passed**, dashboard builds; a clean `origin/main` worktree collects
  1254, so the delta is exactly the **+33** added here. **ADR D17** records the console as a
  second surface that is *not* covered by D4 (the family dashboard stays client-side and
  self-contained) rather than leaving it a silent exception. **Deviation from the plan:** the
  ADR is listed under step 6, but the decision it records is *made* in step 1 and the plan
  asks that it be surfaced for the owner to rule on, so it is written now; step 6's README
  section remains. **No data artifact committed** — the dirty `data/` files from the weekly
  cron were left alone. **For the owner to rule on:** `make console` defaults to port 8765
  and nothing publishes it yet — actually serving it needs a `tailscale serve` (tailnet-only,
  *not* `funnel`) listener, which is a machine-config change outside this PR.

### 2026-09-11 — training — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/94
- Source: plan:ready/0009 (step 2 — the half that never landed)
- Summary: **The preflight has been rejecting this project's training data since the day it was
  written, and nothing ever stopped.** Plan 0009 step 2 asked for two things — add `--strict`,
  and *call it from the training path*. The flag landed in PR #91; the calling never did, and
  that PR's own run-history entry records step 2 as "already shipped". So the tool still only
  printed. This is the exact mechanism behind D15: the fine-tune was trained on a dataset
  `make finetune-preflight` was already failing (100% of records over `max_seq_len`), and the
  ADR was written up as a verdict on the *model* while the warning sat unread. **What matters
  is where the gate lives, not that one exists.** The obvious wiring — have `finetune-prep` run
  the preflight first — would have been theatre: `notebooks/finetune_qlora.ipynb` calls
  `prepare_mlx_data()` **directly**, and the notebook *is* the training path, so a Makefile-only
  gate leaves the real route ungated. The gate went into `prepare_mlx_data()` itself, the single
  chokepoint that writes the `train.jsonl` / `valid.jsonl` that `mlx_lm.lora --data` reads. A
  failing split now raises `PreflightError` and **stages nothing**. It gates on **all three**
  checks rather than just the length budget a literal reading would suggest — a leaked split
  inflates validation as thoroughly as truncation wastes it. **Proved on real data, not only
  fixtures:** fed the article-level `instruct.jsonl` (the shape D15 actually trained on) it
  refuses with `130/130 (100.0%) over max_seq_len=1024`; `make finetune-prep` on today's
  passage-level corpus stages **train=544, valid=130** clean. **A hazard the plan did not
  mention:** refusing is not sufficient, because a previous run's files sit in
  `data/finetune_run/` and `mlx_lm.lora --data` reads the *directory* — a run that "refused"
  could still train on stale data. The refusal now **names** those files. It does not delete
  them; quietly removing the owner's artifacts is its own failure mode. The refusal also carries
  the **rendered report**, so the fix is in the error rather than one CLI invocation away.
  **There is an override here, unlike PR #93's security gate** — `force=True` / `ARGS=--force`.
  The difference is blast radius: forcing wastes the owner's own GPU hours, and step 4 may
  legitimately want to reproduce D15's truncating run for comparison. It is an argument, never a
  default, and `preflight_ok` in the return value records that it was used. The notebook now
  passes `config=cfg`, so raising `max_seq_len` there re-checks the budget at the value the run
  will really use. **TDD'd:** 16 tests, all proved red first. Two pre-existing tests needed
  updating and both were *informative* — their `_rec` helper gave every record an identical
  assistant body, which the new gate correctly reads as a train/heldout leak. **Mutation-tested
  — 10/10 caught:** gate never consulted, defaulting to force, gating only the length budget,
  ignoring the caller's config, dropping the report from the message, not naming stale files,
  *deleting* them instead, hardcoding `preflight_ok`, staging before refusing, and a CLI that
  exits 0 on refusal. **Verification:** `make verify` **exit 0** — ruff clean, **1270 passed**,
  dashboard builds; a clean `origin/main` worktree collects **1254**, so the delta is exactly
  the **+16** added here and nothing was dropped. `training/README.md`'s "why this matters now"
  was **stale** — still describing the length budget as 100% failing, which step 1 fixed in
  PR #91 — and is corrected. Plan 0009's status block now marks step 2 done and records *why*
  the gate is in the function rather than the Makefile, so a future run does not "fix" it back.
  **No data artifact committed;** the weekly cron's dirty `data/` files were left alone.
  **Still the owner's move:** step 4 (retrain + re-measure vs D15) needs hours of local GPU and
  a paid T3 judge, so plan 0009 stays in `ready/`.

### 2026-09-12 — analysis — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/95
- Source: roadmap:#38 (the T3 guard half; dashboard breakdown + per-module defaults deferred)
- Summary: **The ingest arc ends in a crash, and the obvious fix opens a privacy hole.**
  `ingest/review.py::accept_item` appends a manifest entry with **no `file` key**, and
  `load_articles` did `DATA_DIR / entry["file"]` — an unguarded subscript. The first document
  the owner ever *accepts* would not quietly fail to appear; it would raise `KeyError` and take
  the whole analysis pipeline down. `dedupe_manifest_entries`' own docstring already claimed
  such entries are "passed through … the caller skips them anyway" — **the code asserted the
  opposite of what it did.** Nobody has hit it because nobody has accepted an ingested item yet.
  **Why that is not a one-line fix:** `ingest/provenance.py` defaults every new document to
  `privacy: private`, and `predictions._call` set `allow_remote=True` for any `tier >= 3`
  **without checking what it was sending**. T3 is OpenRouter — the only tier that leaves the Mac
  mini. So making ingested documents loadable *is* the change that makes his letters, email and
  books eligible to be posted to a vendor. Harmless so far only because the corpus is 204 public
  Forbes columns; the ingest arc exists to end exactly that. **The gate went into `_call`,
  before the retry loop** — the single chokepoint that sets `allow_remote`, which
  `verdict_backfill`, `voice_eval` and `rag_eval` all import rather than building their own
  request, so guarding it guards all four. That is PR #94's lesson reapplied: what matters is
  where the gate lives. **It fails closed on silence:** `sources=None` is refused, `sources=[]`
  is the explicit "no corpus material here", and anything not provably `privacy: "public"`
  counts as private. **Two callers declare coarsely on purpose** — `voice_eval`'s trial passages
  carry no slug and `verdict_backfill`'s `chat(prompt)` seam has no prediction in hand, so both
  declare the whole corpus; over-refusing costs an eval, under-refusing costs his privacy
  permanently. **A trap the roadmap did not mention:** no manifest entry carries provenance
  today (#29's data migration is still pending), so a naive lookup would read all 204 columns as
  private and refuse *every* paid call the owner makes — `provenance_for_slugs` resolves legacy
  entries through `migrate_articles`, the repo's own statement of what they are. **No data file
  migrated or committed.** **Verification:** `make verify` **exit 0**, ruff clean, **1287
  passed**; a clean `origin/main` worktree collects 1254 and an ID-level diff shows **+33 added,
  zero removed**. **Mutation-tested — 10/10 caught**, including the guard moved *inside*
  `_call`'s `try`, where `except Exception` swallows the refusal and retries it three times with
  backoff. **Deferred on purpose:** `accept_item` writing `data/raw/<id>.json` is the step that
  actually admits private material, and belongs *after* this guard merges. ADR **D18** (not D17
  — PR #93 holds an unmerged D17). The Ask Dad browser tier toggle still sets `allow_remote`
  client-side and is **not** covered; D18 says so rather than implying the boundary is sealed.

### 2026-09-13 — infra — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/96
- Source: plan:ready/0011 (step 2 — the validation core; the HTTP route deliberately deferred)
- Summary: **Plan 0011 step 2, done without touching the file step 1 is still holding.** The
  `/console/api/*` dispatch lives in `bin/serve_dashboard.py`, which is PR #93's diff and is
  **unmerged**. Branching off `main` and adding the upload *route* would have meant either
  conflicting with #93 or re-implementing its dispatch — precisely the add/add trap §3 exists
  to prevent, and the one that left `main` red for four weeks in July. So this PR ships the
  half with no dependency on the route: `ingest/upload.py`, the single place that decides
  whether a client-supplied file may become a path on disk. When #93 lands, the route is a
  thin caller. **The plan already said this was the real work** — "the one piece of this plan
  where a bug is a real vulnerability rather than a defect." **Four decisions worth review:**
  (1) `sanitize_filename` **rejects** rather than repairs — a client sending a path has a
  broken uploader or bad intent, and silently rewriting it into something valid hides both.
  (2) The allowlist is read from the live `HANDLERS` registry, not restated as a literal, so
  registering a handler is the only edit needed to accept a format — PR #92's `.epub` handler
  becomes uploadable the moment it merges, with no edit here. (3) The size cap is applied to
  `len(data)`, never to a claimed `Content-Length`: the header is a claim, the payload is the
  fact. (4) A colliding name is written **alongside** the existing file, never over it — the
  inbox holds the operator's only copy of material that may not exist anywhere else.
  **A dotfile is rejected**, which is not obvious: `scan_inbox` skips names starting with
  `.`, so accepting one would write a file that silently never gets staged — and one test
  asserts the round trip, that a staged upload is actually picked up by `scan_inbox`.
  **Mutation-tested — 13 mutants, and the first pass found a survivor:** the explicit `..`
  check was unreachable. Once every separator is rejected a name cannot address a directory
  at all, and a bare `..` is already caught as a dotfile, so the rule could be deleted with
  no test noticing. Deleted rather than left as an untested line that reads like load-bearing
  security; the reasoning is now a comment and an `architecture.md` sentence, because the
  next reader's instinct will be to add it back. Re-run: **12/12 caught, zero survivors.**
  **Verification:** `make verify` **exit 0**, ruff clean, **1297 passed**, dashboard builds;
  a clean `origin/main` worktree collects 1254, and an ID-level diff shows **+43 added, zero
  removed**, all in `tests/test_ingest_upload.py`. **No route, no data file, no new
  dependency.** **Deferred:** the route wiring and steps 3–6; plan 0011 stays in `ready/`
  with a status block at the top recording exactly which half of step 2 is done, so a future
  run continues instead of rewriting the module.

### 2026-09-14 — infra — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/97
- Source: plan:ready/0011 (step 3 — the decision core; the HTTP routes deliberately deferred)
- Summary: **The plan asked the console to call "`ingest/review.py`'s existing decision
  functions". They did not exist.** Only `accept_item` was callable; **reject and edit were
  inlined in `run_cli`'s prompt loop**, wired to `input_fn` — a route could not have reached
  them without reimplementing them, which is how the CLI and the console would have drifted
  into two different answers to "what does accepting mean". So this PR builds the core:
  `apply_decision` (one entry point for accept/edit/reject, persisting queue item *and*
  manifest), `edit_item`, `reject_item`, `validate_field`, and `queue_view`/`item_view` for
  the listing payload. **`run_cli` was then rewired onto the same functions**, so the plan's
  verification criterion — "a queue item accepted through the API produces the same result as
  the CLI path on the same fixture" — is now structural rather than hopeful; a test asserts
  the two paths reach byte-identical manifests and queue files. **Three things worth review:**
  (1) **A decided item is refused.** The CLI could never double-accept because it skips
  non-pending items, but an HTTP route with no guard would file the same document into the
  corpus twice on a repeated POST. (2) **`queue_view` never carries document bodies** — a book
  is tens of thousands of words defaulting to `privacy: private`, and a listing has no reason
  to ship them. (3) **Validation precedes every write**, so a refused correction leaves both
  the queue file and the manifest untouched rather than half-applied. **One real behaviour
  change:** typing a typo after retyping a title used to discard the retyping; corrections are
  now kept. **Routes deferred, same reason as #96:** `/console/api/*` dispatch lives in
  `bin/serve_dashboard.py`, which is #93's still-unmerged diff. **Lint scope left alone:**
  `ingest/` is unlinted, but **PR #92 already fixes that** (`LINT_PATHS`, the pre-commit regex
  and `test_lint_scope.py`) — duplicating it here would have been a direct add/add conflict on
  the Makefile, which is the failure mode §3 exists to prevent. **Mutation-tested:** 14
  mutants across the new code; the two survivors were real gaps in the *CLI* paths (a reject
  with no reason, and an out-of-vocabulary answer at the edit prompt), both now covered, and
  the last survivor is an equivalent mutant that rewrites the manifest with identical content.
  **Verification:** `make verify` exit 0 — ruff clean, **1293 passed**, dashboard builds; a
  clean `origin/main` worktree collects **1253 passed, 1 skipped**, so the delta is exactly
  the **+40** added here (`test_ingest_review.py` goes 9 → 49).

### 2026-09-20 — infra — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/109
- Source: plan:ready/0011 (steps 2+3 — the routes both merged cores were built for)
- Summary: **The two cores were finished and waiting; the routes they were built for had never
  been written.** PR #96 shipped `ingest/upload.py` and PR #97 shipped `apply_decision`, each
  deferring its HTTP route because step 1's `/console/api/*` dispatch was unmerged at the time
  — the add/add trap §3 exists to prevent. #93 is on `main` now, so this PR writes all three:
  `POST /console/api/upload`, `GET /console/api/queue`, `POST /console/api/review`, as the thin
  callers they were designed to be. **Nothing in `ingest/` was re-decided**, which is the whole
  point: the CLI and the console cannot drift into different answers to "what does accepting
  mean". **Five things worth review:** (1) **The size cap is now enforced twice on purpose.**
  `stage_upload` caps `len(data)` — the payload is the fact, a `Content-Length` is only a claim
  — but that check can only speak once the bytes are in memory, so a declared 4 GB upload
  would have been a memory-exhaustion on the Mac mini before the module got a say; the route
  refuses the *claim* first, and a test proves it refuses without reading. (2) **Uploads are
  raw-body, not multipart** — filename in the query string, bytes as the body. Stdlib `cgi` is
  gone in 3.13, and a hand-rolled multipart parser in front of the one endpoint that writes
  attacker-named files to disk is new attack surface exactly where the plan says a bug is a
  real vulnerability rather than a defect. (3) **`'fields'` is type-checked at the route**:
  `edit_item` calls `.items()` on it, so `"fields": "title"` would have been an `AttributeError`
  — a 500 and a traceback instead of something an operator can act on. (4) **The response
  carries the final filename, never the server path**; the inbox never overwrites, so a
  collision renames, and the rename is the one thing the operator must be told. (5) **The
  ingest import is lazy**, inside the handlers: the family dashboard is read-only and must keep
  serving even if the ingest tree cannot be imported. **One bug caught before it shipped:**
  `edit_item` stamps every date it accepts as `approximate`, so a page that resent all five
  metadata fields would have quietly demoted a confident date on a plain Accept click. Only
  fields the operator *changed* now travel with the decision, and a live-browser test pins it.
  **Mutation-tested — 17 mutants, 2 real gaps found.** Nothing covered `MAX_JSON_BYTES`, so
  deleting the body cap stayed green. And `if not filename` survived deletion because
  `sanitize_filename` already refuses an empty name — identical status code either way.
  **Resolved differently from #96's `..` rule**: that one was unreachable and was deleted,
  this one is reachable and changes the *message* ("empty filename: ''" describes a name the
  client never sent), so the test now asserts the reply names the missing parameter. Re-run:
  **17/17 caught, zero survivors.** **Verification:** `make verify` **exit 0** — ruff clean,
  **1599 passed**, dashboard builds; an ID-level diff against a clean `origin/main` worktree
  shows **+42 added, zero removed** (1556 → 1598 collected at the time of the diff, plus the
  one mutation-driven test added after), all in the two new test files. **12 of those run in
  live headless Chromium** against the real server — a file chosen in a file input lands on
  disk, an Accept click lands in the manifest, and hostile markup in an extracted title renders
  as text. **Plan 0011 stays in `ready/`:** steps 4–6 remain, and its status block now points
  the next run at the job runner, including the trap that uploading only fills `data/inbox/` —
  staging into the queue is still `make ingest` until step 4 lands.

### 2026-09-21 — infra — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/111
- Source: plan:ready/0011 (step 4 — the job runner)
- Summary: **The console can turn the crank.** Uploading filled `data/inbox/` and then the page
  told the operator to go run `make ingest` at a terminal; that note is now the button it was
  apologising for. New top-level `console/` package: `console/jobs.py` is the state machine,
  `POST`/`GET /console/api/job` and `GET /console/api/job/log` are the routes, and the page's
  step-4 placeholder is a job panel with a live log. Six registered jobs — `ingest`,
  `finetune-prep`, `finetune-preflight`, `voice-style`, `train`, `voice-eval` — as argv lists of
  `python -m module`, never shell strings, from a closed registry: an operator picks a name,
  never a command. Three rules: **never in the request handler** (a training run in a handler
  thread is a hung tab and a leaked thread on this stdlib server); **one job at a time, refused
  with a 409 rather than queued** (two trainers on one GPU is a corrupt result, not a slow one);
  and **liveness re-derived from the pid on every read**, because the state file survives a
  crash and the process does not — a `running` record with nothing behind it would otherwise
  refuse every future job forever. **One deliberate deviation from the plan:** step 4 says to
  reuse `_proxy`'s SSE for the log tail; it polls by byte offset instead, because SSE holds a
  handler thread per viewer for the length of a training run and still needs tearing down at
  job end, while an offset poll delivers each line exactly once, costs a stat and a seek, and
  survives a closed laptop. Recorded in the plan's status block so a later step doesn't read
  the original instruction and undo it — flagged in the PR for the human to overrule.
  **A race the live browser test caught while every unit test was green and wrong:** running a
  job in a real browser intermittently reported `interrupted` for a job that had *succeeded*.
  Two races, one symptom — a poll landing between the child's exit and the watcher's write
  reconciled a `running` record with a dead pid, but `interrupted` has to mean *nobody is coming
  to write the real answer*, and the page stops polling on a terminal state so the wrong word
  was permanent; and both writers then collided on a single `job.json.tmp`, where the first
  `replace` moved the file out from under the second and the lost write was the job's final
  outcome. Runs are now tracked by log name while watched, and the temp name is per-thread.
  **Mutation-tested — 29 mutants, 28 caught; the first pass found five survivors that were four
  real gaps.** Nothing exercised the real `_pid_alive` (every other test injects `alive=`, so a
  check that always answered `True` would have wedged the runner on the first crashed server),
  nothing pinned the non-clobbering log open (two runs in the same second would have merged into
  one file), nothing asserted the child's stderr reaches the operator's log rather than the
  server's, and nothing covered the `finally` that releases a run whose watcher died mid-write.
  The lone survivor swaps the atomic `replace` for a direct write — no deterministic test can
  observe a torn read. **Verification:** `make verify` — ruff clean across the widened
  `LINT_PATHS`, **1650 passed**, zero warnings, dashboard builds; `__pycache__` cleared before
  every red→green proof. **No test starts a real pipeline job:** the state machine runs on a
  fake spawn, the route and page tests register a throwaway `python -m this`, and the two tests
  naming `ingest` never spawn it (one gets a 409 from a pre-written busy record, the other has
  `Popen` patched to fail). The job panel is exercised in **live headless Chromium** against the
  real server through the Basic-Auth gate. **Security posture unchanged but worth more:** the
  console is still tailnet-only and refuses to start under Funnel, and the new POST is in the
  401 table with an assertion that an unauthenticated start leaves the runner `idle` — refused
  before it can spend an afternoon of GPU. **Plan 0011 stays in `ready/`:** steps 5–6 remain,
  and its status block now points the next run at **step 5, the scoreboard**, which is the point
  of the whole plan and finally has the runs to score.

### 2026-09-22 — analysis — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/112
- Source: plan:ready/0011 (step 5 — the scoreboard)
- Summary: **The dial the flywheel was missing, minus its face.** Geo-LLM stalled because a
  failed one-shot got shelved by an ADR and nobody could see whether a later change helped;
  `analysis/scoreboard.py` is the arithmetic that answers "did this run beat the last one?"
  It computes nothing of its own — it reads what the harnesses already write (`voice_eval.json`
  win-rate / avg-rank and the style block's TTR and hinge-word rate, `rag_eval.json`'s grounding
  and citation numbers, a preflight report's `checks.length_budget.pct_over`) and the run series
  `voice_candidates.append_history` already appends. **Shipped as the core without the route,
  deliberately**, following the same split the plan's own steps 2 and 3 took: the validation core
  (#96) and decision core (#97) merged before PR #109 added their routes as thin callers, and the
  plan says outright that the console is "a second *front end*, not a second implementation".
  So the module sits in `analysis/` beside the harnesses it reads, and `GET /console/api/scores`
  is left for the next run. That also keeps it clear of step 4 (PR #111, still open), which
  creates `console/` and edits the `Makefile`, `.pre-commit-config.yaml`, `serve_dashboard.py`
  and `console.html` — four shared files an add/add conflict could have been resolved wrongly in,
  which is the exact failure that left `main` red for four weeks (#73). **The design judgement
  worth reviewing is that direction is a property of the metric, not of the renderer.** Every
  delta carries `better`/`worse`/`flat`, because a bare signed number is misread on two of these:
  `avg_rank` improves by *falling*, and TTR and hinge-word rate are **toward-a-target** metrics
  rather than more-is-better ones — D15's fine-tune over-used his distinctive vocabulary at ~2×
  the natural rate (101 vs 46 per 1k), so scoring that "lower is better" would have rewarded a
  model that had lost his voice entirely. The target is the current report's own `real` source,
  re-measured as the corpus grows, falling back to D15's recorded numbers. **One bug the real
  data caught that no unit test would have:** running the CLI over the committed history showed
  `D_shot_rag` being scored against `C_shot` — D20 recorded a 2×2 in a single day, so "the run
  before" is a different *condition* whose arms are differently named and were never
  alternatives. The previous run is now the last earlier run of the **same experiment**, which
  makes the dial honestly read `unknown` until a second run of one condition lands. D15 is
  carried as the standing `BASELINE` so every run is read against the record it has to beat.
  **Verification:** `make verify` — ruff clean, **1661 passed**, dashboard builds; 59 new tests,
  each watched fail first; `__pycache__` cleared before the red→green proofs. The repo's own
  doc-coverage gate went red until `docs/architecture.md` described the new module — working as
  intended. **Plan 0011 stays in `ready/`:** steps 5's route and step 6 remain, and the status
  block now records the plan correction that its "small append-only run history" already exists.

### 2026-09-23 — docs — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/113
- Source: plan:ready/0011 (step 6 — docs + ADR)
- Summary: **The console's two unwritten decisions, written down — and a gate so the writing
  can't rot.** Plan 0011's security section says outright: "Raise it in the PR body explicitly
  so the owner rules on it." A PR body scrolls away, so this is **ADR D21** instead. It records
  two things. First, the console is a **second surface, not an exception to D4** — D4 makes the
  family dashboard fully client-side so one `index.html` opens anywhere forever, and the console
  wants the opposite (it writes `data/inbox/`, mutates the manifest, will spawn subprocesses);
  bolting it onto the artifact would quietly turn the archive into software someone has to keep
  running. D4 stands unamended. Second, the **three fail-closed gates**: off unless
  `DIGITAL_DAD_CONSOLE` is exactly `1` (with `/console.html` withheld from the static handler
  too, since routing `/console` alone would not stop anyone holding the dashboard password from
  asking for the page by name); a startup refusal if the listen port is Funnel-exposed; and a
  refusal *also* when Tailscale is installed but its state cannot be read — an unanswered "is
  this port public?" is not a no. The escalation being guarded is real and worth naming: before
  the console, a leaked dashboard password meant a stranger read Forbes columns that were
  already public; after it, a stranger writes files and starts processes on the Mac mini.
  **The README had no mention of the console, the inbox, or the env var** that enables any of
  it, so the section was written too — enable line, the refusal, the five live routes, and what
  upload validation actually rejects. **The part worth reviewing is the gate, not the prose.**
  `tests/test_docs_coverage.py` now reads `CONSOLE_ROUTES` from the server, the extension
  allowlist from the ingest handler registry (**both** directions: a registered format must be
  listed, and a listed one must be registered, so the README can't promise a `.pdf` upload the
  console would refuse), and the default port from the Makefile's `CONSOLE_PORT`. When step 4's
  `/console/api/job` and step 5's `/console/api/scores` land, the suite goes red until the
  README names them. **Mutation-checked rather than trusted**: these guards passed on their
  first run, which proves nothing, so six mutants were run — drop `.mbox` from the list, claim
  `.pdf`, change the port, undocument a route, remove the prefix lookahead that stops
  `/console/api/job/log` from vacuously documenting `/console/api/job`, and break the section
  splitter. **6/6 caught**, files restored byte-identical.
  **Why step 6 and not step 5's route, which the plan asked for:** `analysis/scoreboard.py` is
  not on `main` — it is in PR #112, still open — and step 4's `console/` package is only in
  #111. The route had nothing to call. The alternatives were stacking on another `daily/*`
  branch or re-implementing the scoring core, and the plan warns against the second in three
  separate places. **Every remaining piece of plan 0011 is now blocked on a merge, not on an
  implementation**, which is worth knowing before tomorrow picks it up.
  **Note on this file:** the entry above this one is 2026-09-21. The 2026-09-22 entry is real
  but lives in unmerged PR #112, so a §5b tally of "the last 7" will read short until #112
  lands — a merge-order artifact, not the 2026-09-19 deletion recurring.
  **The ADR found two real security gaps, and that is the result worth reading.** A
  fresh-context review was asked to check every claim in D21 against the source rather than to
  review the prose, and two claims turned out to be aspirations. (1) The withhold that keeps
  `/console.html` out of the family artifact compared the **raw request path** against a
  literal string. `translate_path` percent-decodes *after* that check runs, and macOS matches
  filenames case-insensitively — so with the console disabled, `/console%2Ehtml` and
  `/CONSOLE.HTML` both served the console page. Reproduced live against a real server before
  fixing: three spellings, one file, only one of them refused. It now compares **file identity**
  (`os.path.samefile`) rather than spelling. (2) `DIGITAL_DAD_ALLOW_OPEN=1` let the console run
  with **no password at all** — `_authed()` returns `True` whenever `PASSWORD` is empty. That
  bargain was struck when the worst case was a stranger reading columns that were already
  public; it does not transfer to a surface that writes files and starts processes, so the
  console now refuses to start without a password. The dashboard keeps the escape hatch. Both
  were caught by reviewing the *ADR* against the code, which is the argument for writing the
  ADR — and the caution that an unverified claim in `decisions.md` is worse than an absent one,
  because the next session builds on it.
  **The review also showed the new guard was satisfiable without being true**, in three ways
  now closed: routes were matched anywhere in the README rather than within the console
  section; the port check was a bare-substring match, so `CONSOLE_PORT=8000` — the exact Funnel
  collision D21 exists to prevent — would have passed green against the prose "keeps it off the
  dashboard's 8000"; and the extension check was lowercase-only, so a promised `.PDF` upload
  satisfied both directions. Three more mutants, all three now caught. Prose claims ("PDFs are
  accepted") stay uncovered on purpose — matching format names in English fires on the word
  "markdown" in a sentence that promises nothing.
  **Verification:** `make verify` **exit 0** — ruff clean, **1638 passed**, dashboard builds;
  `__pycache__` cleared before the red→green proofs. Every test was watched fail first: the
  five route-coverage tests naming each undocumented route, and the five path spellings each
  serving the page before the fix. Nine mutants across the two rounds, nine caught, files
  restored byte-identical.

### 2026-09-24 — analysis — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/114
- Source: plan:ready/0011 (step 3's deferred slice — the `data/ingest/rejected/` move)
- Summary: **Rejects now leave the queue directory, and the four places that counted them
  followed.** Plan 0011's numbered steps are all blocked on a merge — step 4 is PR #111, step
  5 is #112, step 6 is #113, none landed — so the route that remains
  (`GET /console/api/scores`) had nothing on `main` to import. Rather than stack on another
  `daily/*` branch (§11) or re-implement the scoring core (the plan warns against that in
  three separate places), this run took the one piece the plan had already carved out and set
  aside in writing: *"Step 3's `data/ingest/rejected/` move is deliberately not done: it
  changes the on-disk layout and makes `queue_summary`'s rejected count read from a second
  place, which deserves its own slice."*
  **Why it was worth doing rather than cosmetic:** a reject is never deleted, so its extracted
  documents — a book is tens of thousands of words — were re-read on every single queue
  listing, forever, and the pile only grows. `quarantine()` moves the item to
  `data/ingest/rejected/`, paired to the queue by `rejected_dir_for()` rather than configured
  separately, so no caller can point one somewhere the other is not; there is deliberately no
  `CONSOLE_REJECTED_DIR` for the same reason. The write happens **before** the queue copy is
  dropped, so an interrupted move leaves a duplicate rather than nothing — a rejected
  extraction may be the only copy of the material.
  **The plan's "second place" warning was the whole difficulty, and it was worse than one
  place.** Four read sites had to change. The two obvious ones matter most: `GET
  /console/api/queue`'s totals, and — the one that would have been a genuine regression —
  **dedup**, because `data/inbox/` is never emptied, so without reading the quarantine every
  `make ingest` would have re-queued every file a human already rejected. The two *non*-obvious
  ones were found only by watching tests fail: the CLI's closing report announced
  `0 rejected` in the same breath as `✓ rejected`, and its opening line then disagreed with its
  own closing line about the same queue (`Loaded 1 item(s)` vs `Queue: 2 item(s)`).
  **One error-contract detail held deliberately:** `apply_decision` searches the quarantine as
  well, so a second reject is still a 400 (*already decided*) and not a 404 (*never heard of
  it*). Moving the file must not change what the console tells the operator. No migration shim
  was written — `data/ingest/` does not exist on the owner's machine, so there is no legacy
  reject to migrate, and a shim for an impossible case is just a second code path.
  **Verification:** `make verify` **exit 0** — ruff clean, **1614 passed**, dashboard builds;
  `__pycache__` cleared first (stale `.pyc` on this external volume has faked a green proof
  before). Every behaviour change was watched red first — 5 failures on the first run, then 2
  more for the counting bugs, each re-run individually. **6 mutants, 6 caught**, `git diff`
  byte-clean afterwards (restored from in-process copies, never `git stash`).
  **Note on this file:** the entry above this one is 2026-09-20. The 09-21, 09-22 and 09-23
  entries are real but live in unmerged PRs #111, #112 and #113 — a merge-order artifact, not
  the 2026-09-19 deletion recurring. A §5b tally of "the last 7" will read short until those
  land, and should say so rather than tally a file it knows is incomplete.

### 2026-09-25 — family — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/115
- Source: roadmap:family (#48 — deliver the year-in-review digest)
- Summary: **Roadmap #48 says "generalize the glob." Doing literally that would have undone a
  guard this log installed on purpose.** The 2026-09-13 entry records it: `latest_email_payload`
  globs `on_this_day_*.html` *specifically* so a year-in-review file sharing `data/cron/emails/`
  cannot be drafted as the weekly note. Widening to `*.html` would have made the newest file of
  either kind win — the exact bug the narrow glob prevents. So the glob was not widened; delivery
  learned about **kinds** instead. A frozen `EmailKind` registry (`label`, `pattern`, `log_name`,
  `detail_fields`) gives each keepsake its own pattern, and adding a kind is a registry entry,
  never a looser pattern. **The glob was only one of three hard-codings.** Fixing it alone would
  have produced a dry run reading "On This Day / From the archive / Headline: N/A" for an annual
  digest: the log path and the dry-run's field labels were hard-coded too. All three now derive
  from the kind, so the annual digest reports Year/Articles/Words under its own heading. The old
  flat `headline`/`matched_article` payload keys were **removed rather than kept alongside**
  `details` — two mechanisms for one job is how they drift. **The digest had no log at all**, so
  even a correct reader had no subject to find; `year_in_review.run()` now appends a record, and
  `on_this_day.py`'s hard-coded log path was re-pointed at `log_path_for("on-this-day")` so
  writer and reader cannot disagree about where the weekly log lives. **A footgun caught by its
  own test, mid-implementation.** `run()` first took `log_path` as its own argument defaulting to
  the live cron log — and a *pre-existing* test that passed only `email_dir=tmp_path` promptly
  appended a pytest temp path to the real `data/cron/year_in_review.jsonl`, which `make
  send-year-in-review` reads. It would have reported a subject for a file that does not exist.
  The parameter was **deleted**, not defaulted more carefully: the log path is now derived from
  `email_dir.parent`, so redirecting the render necessarily redirects the log. Same
  "paired, not separately configured" shape as `rejected_dir_for()` in #114. The regression test
  was written first and watched fail. **Mutation-tested — 14 mutants, 14 caught, zero survivors**
  (glob widening, unknown-kind silently defaulting, kind-ignoring log path, reversed sort,
  truncate-instead-of-append, log-written-on-a-dry-run, dropped subject). This mattered more than
  usual because every new symbol can only fail as an `ImportError` first, which proves nothing
  about the assertions. **The trap that nearly made this a false green — read this one.** After
  the harness ran, `make verify` passed **1623/1623** while the *live* `make send-year-in-review`
  printed a full path where the source plainly said `emails[0].name`. Mutant M9 was
  `emails[0].name` → `str(emails[0])`: **same byte length**, so at this volume's mtime
  granularity Python kept the mutated `.pyc` after a byte-correct restore. The known
  `__pycache__` hazard, but with a new and worse symptom — **stale bytecode does not always show
  up as a red test.** A green suite was not evidence the bytecode was current; only running the
  real command was. Cleared and re-verified. Two other loose ends were chased rather than waved
  off: seven tmp-path records in the live log turned out to be mutant M12 (the one that breaks
  the pairing) doing exactly what it was written to do, not a leak in the shipped code — the full
  suite leaves the live log untouched, confirmed by deleting it and re-running. And a +23 test
  delta against a +22 hand-count reconciled to `test_makefile_targets.py`, which auto-derives a
  parametrized case per documented target, so documenting `make send-year-in-review` generated
  its own test. **Verification:** `make verify` **exit 0** — ruff clean, **1623 passed**, dashboard
  builds; ID-level diff against a clean `origin/main` worktree shows **+23 added, zero removed**
  (1600 → 1623). Both kinds confirmed live: the digest reports "2024 — A Year in the Archive",
  12 articles, 24,775 words, and `make send-on-this-day` is byte-for-byte unchanged in behaviour.
  **A documented refusal:** the anthology is deliberately *not* a kind, because mailing it needs
  a PDF attachment the Gmail-MCP `html_body` payload cannot carry — recorded in the README so the
  next run does not mistake the omission for an oversight. Nothing here sends mail; D9 holds.

### 2026-09-26 — dashboard — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/116
- Source: roadmap:#38 (the PARTIAL dashboard remainder)
- Summary: **The archive now says what it is made of, and the honest answer is uncomfortable:
  181 items, 340,720 words, 100% `article`, 100% `george`.** Roadmap #62 keeps the LoRA track
  open on the hypothesis that every run so far was token-starved, and #38's remainder asked for
  a corpus-composition panel — but nothing in the repo answered the prior question of what the
  corpus actually contains. New `analysis/corpus_composition.py` + a panel at the top of the
  Raw Corpus tab, which is where it belongs: beside the corpus it describes, not as an 18th nav
  tab. **Three obvious implementations would each have produced a dial that lies, and all three
  were caught by reading real data rather than by reasoning.** (1) Tallying `load_articles()`
  would report "0 books" forever: `ingest.review.accept_item` appends a manifest entry with no
  `file` key, `load_articles` skips exactly those, and nothing in `ingest/` ever writes
  `data/raw/<id>.json` — so **every accepted ingest item is currently invisible to the entire
  analysis pipeline**. The module therefore reads the *manifest*, and reports unreadable
  material as its own line rather than dropping it, so the gap is visible instead of silent.
  (2) Counting documents would describe a different archive than the one a model reads — one
  ebook is ~80k words, roughly today's whole corpus — so shares are **word** shares, and the
  panel says so on screen. (3) Tallying raw manifest entries would over-report by 23 items and
  37,728 words (11%), because the manifest carries http/https twins of the same file; it reuses
  the loader's own `dedupe_manifest_entries` so the repo collapses twins in one place, not two.
  **A fingerprint-skip trap, avoided deliberately and pinned with two tests:** the corpus
  fingerprint hashes what `load_articles` returns, so the arrival of a book leaves it unchanged
  — gating this module on `_should_run` would have pinned the panel at "100% article" through
  the very event it exists to report. It reads only the manifest, so running it every time is
  free. **Mutation-tested — 11 mutants, 11 caught, no survivors**, which was the point: every
  new symbol's first failure is an `ImportError`, and that proves nothing about the assertions.
  The mutants worth naming are the two that exist because a green suite lied here before: adding
  a field to `compose`'s return without updating `_EMPTY_DEFAULTS` (a fresh clone would render
  `undefined` while every string assertion stayed green), and rendering row cells with
  `.innerHTML`. **The panel is exercised in live headless Chromium**, not only as a grep over
  `template.html`, because a string match cannot tell whether the thing renders: the XSS test
  feeds a modality name of `<img src=x onerror=...>` — provenance an operator controls — and
  asserts `window.__pwned` stays undefined, and the unreadable-material test asserts the note is
  *visible*, since it is built hidden and rendering 80,900 un-analyzable words into a `hidden`
  element would be this panel's worst failure. That live pass also cost an hour to a
  non-bug: tab renders are deferred 50ms after the click so `display:block` lands before D3
  measures widths, so the first fresh-clone assertion raced the render. Waiting on the render
  rather than on a duration; noted in the test so the next person doesn't read it as flakiness.
  **Verification:** `make verify` — ruff clean, **1682 passed**, zero warnings, dashboard builds;
  `__pycache__` cleared before every red→green proof and before each mutant. Test delta measured
  against a clean `origin/main` worktree rather than estimated: **1650 → 1682 collected** (30 new
  tests in two files, plus 2 auto-parametrized cases the repo's own coverage gates added on their
  own). Both dashboard paths exercised end to end: the real injection (181 / 340,720) and the
  fresh-clone stub fallback, by moving the artifact aside and restoring it.

### 2026-09-27 — dashboard — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/119
- Source: plan:ready/0011 (step 5's route and panel — the last open piece; plan moved to `plans/done/`)
- Summary: **The flywheel has a dial.** #111–#114 merged on 09-26, which unblocked the one piece of
  plan 0011 left: `GET /console/api/scores` and the scoreboard panel. The route is the thin caller
  the plan asked for. It resolves four paths (`CONSOLE_VOICE_REPORT_PATH`, `…_RAG_REPORT_PATH`,
  `…_HISTORY_PATH`, `…_TRAINING_DIR`, all `None`-means-default), forwards `?experiment=`, and
  serializes `scoreboard.scoreboard()`. **One addition to the core was unavoidable:**
  `scoreboard()` took a preflight report as a parameter, but the preflight writes no file, so
  nothing could supply it. `preflight_report()` runs it (~16 ms on the real 667-record split,
  a char-count estimate) and is total like `read_report`; the CLI gained `--training-dir` so it
  and the console report the same number. **The page prints verdicts and never computes them.**
  A live-Chromium test pins why: a fine-tune whose TTR *rises* from D15's 0.35 to 1.20 moved
  further from his real 0.70, so the panel must say `worse`. Verdicts carry a glyph and a word,
  not colour alone. **Self-review found one real bug, now fixed:** `history_rows()` promised to
  skip malformed lines, but `5` or `[]` parsed fine and reached `group_runs`' `.get()`, which
  would have turned the scores route into a 500. **Also restored eight run-history entries**
  lost to merge-time clobbering: #83–#87 (08-20 → 09-05) and #111–#113 (09-21 → 09-23), each
  verbatim from its merge commit. Every merged `daily/*` PR now appears in this file.
  **Verification:** `make verify` exit 0 — ruff clean, 1792 passed, dashboard builds. An ID-level
  diff against a clean `origin/main` worktree shows zero tests removed. **14 mutants, 14 caught.**
  On the owner's real data the dial reads `unknown` everywhere, as the plan predicted: one run
  per experiment, and D20 wrote its reports with `--output`, not to `voice_eval.json`.

### 2026-09-28 — training — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/120
- Source: roadmap:#41 (first slice)
- Summary: **The training set is now his written voice by rule, not by accident — and a crash
  that was one accepted ingest item away is gone.** `training/prepare.py` indexed
  `entry["file"]` on every manifest entry, but `ingest.review.accept_item` writes none, so the
  first book the owner accepted would have killed `make training` (and `make all`) with
  `KeyError: 'file'` — reproduced red before fixing. #116 found that ingested items are
  invisible to *analysis*; training did not skip them, it crashed. New `training_exclusion()`
  decides from `provenance` what may train: `authorship: george`, a written modality, a raw
  file. Talks (`spoken`) and co-authored pieces (`not-his`) are left out of **every**
  artifact, not just the splits; a modality in neither set fails closed (`unclassified`), and a
  test pins that every value in `ingest.provenance.MODALITIES` is classified exactly once, so
  adding one forces a decision. Policy is checked before readability, so the `unreadable`
  count is exactly the material that *should* train but cannot yet — the number that says
  when #38's raw-file gap starts costing tokens. Passage records carry `modality` beside
  `shape`; it rides through `voice_trials` and `voice_eval` onto every judged record, and both
  `aggregate()` and `aggregate_style()` add a `by_modality` slice beside the pooled headline.
  **On the real corpus it is a no-op, deliberately:** prepare run into a temp dir gives 540 +
  127 passages identical to the owner's split apart from the new key, and the other four
  artifacts byte-identical; an offline style pass over 12 real held-out trials gives one
  `article` slice equal to the pooled summary, and the markdown suppresses a one-slice
  breakdown. The value arrives with the first talk or letter. **Not done (next slice):**
  ingested items still have no raw file (#38's gap), so written ingest material is counted
  `unreadable` rather than trained on; per-modality *conditioning* (a modality-aware system
  prompt) is left until there is a second modality to condition on.
  **Verification:** `make verify` exit 0 (ruff clean, all tests pass, dashboard builds);
  `__pycache__` cleared before every red→green proof. **16 mutants, 16 caught.**
  **Log housekeeping:** restored #116's 09-26 entry, dropped when #115 merged after it
  (verbatim from `a2cbd65`). `main` is also missing 09-21 → 09-24; open PR #119 restores
  those, so they are not duplicated here — merging #119 after this will conflict in this file,
  and the resolution is keep both, ordered by date.

### 2026-09-29 — infra — ready-for-review
- PR: #121
- Source: roadmap:#47
- Summary: The six derived builders (`intellectual_arc`, `reading_room`, `calhoun_isms`,
  `entity_graph`, `entity_stance`, `contradictions`) now run inside `make analyze`, so the weekly
  cron refreshes them without any change to `bin/`. **Selection:** `main` green; 2 open daily PRs
  (#119, #120, both ready-for-review, so nothing to resume); `plans/ready/` holds only 0011, which
  #119 closes; no pins. For the cold-path tally I read the last 7 entries **with #119's restored
  09-21 → 09-24 and 09-27 entries included**, because `main`'s log still lacks them (the tally on
  `main` alone would have been wrong): analysis 2, dashboard 2, docs/family/training 1 each,
  **infra 0, scraper 0**. Scraper has nothing unstarted, so the pick was infra. #47 and #63 are
  both P2·S; I took #47. **Design:** the builders are gated on an `inputs_fingerprint`, an MD5
  over the corpus fingerprint plus the bytes of the upstream JSON each reads, not on the corpus
  alone. That is the actual cause of the staleness: `themes.json`/`entities.json` were regenerated
  on 09-19 with the corpus unchanged (boilerplate pruning), so a corpus-only gate would have kept
  every derived tab frozen anyway. Failures are crash-isolated: a crash is logged, the rest still
  run, the failed builder is not recorded (so it retries next run), and the process exits 1 so
  the weekly step reads `failed`. **Real data (sandbox copy in `/tmp`, so the owner's tracked
  outputs and `runs.jsonl` are untouched):** run 1 builds all six (~47s, 41s of it
  `contradictions`). Run 2 skips all six. A real `themes.json` edit re-runs only its three
  dependents. `--force` re-runs everything. The refresh is not cosmetic: the Reading Room goes
  175 → 180 articles, and the entity graph goes 192 → 171 edges after the 09-19 pruning.
  **Mutation-tested: 10 mutants, 10 caught.** One mutant first looked like a survivor. The
  harness had replaced the *first* `sys.exit(1)` in the file, the `--local/--remote` guard, not
  the new one. Applied by hand to the right line, it was caught. `__pycache__` was cleared before
  every run. **Log note:** this entry is appended after 09-28's. #119 carries the restored
  09-21 → 09-24 and 09-27 entries, so whichever merges second will conflict here. Keep both
  sides, ordered by date.

### 2026-09-30 — ingest — ready-for-review
- PR: #122
- Source: roadmap:#34
- Summary: **`.pdf` ingest handler + no-text-layer detection — the first user of the `ingest`
  extra (`pypdf>=5.0`, pure Python; in `all` and CI).** **Category pick:** `main`'s log is
  missing 09-21→09-24 (restored by #119) and **09-26 (#116), dropped again when #115 merged
  after it (restored by #120).** So the last 7 were rebuilt from merge commits + open
  PRs #119–#121: docs, analysis, family, dashboard ×2, training, infra. `scraper` was least
  worked but has no open items (#8–#10 done), so `ingest` (last run 09-05) was next, and #34 is
  the roadmap's own next step after #41. **Design:** pypdf's *layout* extraction, because the
  plain mode drops the vertical gaps that are a PDF's only paragraph breaks. A mutation run
  confirmed the paragraph test fails without it. Wrapped lines are rejoined, and bare folios on a
  page's first/last line are dropped. Whitespace is normalized directly rather than via
  `clean_text`, whose Forbes-boilerplate regexes (`I am a.*?contributor`) would eat prose. Scanned
  pages are named in a warning deferring them to OCR (#36); confidence is the share of pages read,
  and a fully scanned file stages at 0.0. Password-protected → refused. Permissions-only (empty
  user password) → opened. The creation date is kept as *approximate* (it dates the file, not the
  writing), and every PDF's modality is flagged as a guess. **Missing pypdf** → new
  `MissingDependency`: the file is counted as skipped, `make ingest` prints the install hint, and
  **nothing is staged**, so no empty placeholder outlives the install. **Depth — a pre-existing
  bug this PR would have made common:** every refused/scanned file extracts to the same empty
  text, so the second one was reported "already queued" and never reviewed. `stage_file` now
  keys text-less extractions on the file bytes. **Verified beyond fixtures** on a real Chromium
  PDF (justified text, page-number footer): paragraphs intact, folio gone. `make ingest` twice →
  staged 2, then 2 already queued.

### 2026-10-01 — analysis — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/123
- Source: roadmap:#43
- Summary: **The positions index — what he held to be true, grouped by subject, with his
  won/lost record.** `analysis/positions.py` → `data/analysis/positions.json` (`make positions`),
  built to the approved 2026-09-07 spec: 611 adjudicated claims across 402 topic strings fold
  into **107 subjects** (inflation 70 claims: 9V/25M/27W; Fed policy 40; energy 33...), verdicts
  through `adjudicate.effective_verdict` so a human ruling wins. **Category pick:** `main`'s log
  is again missing 09-21→09-24 and 09-26 (restored by the open #119/#120), so the last 7 were
  rebuilt from branches + merges: analysis 09-24, family, dashboard ×2, training, infra, ingest.
  `docs` and `scraper` have no open items; `analysis` was least recent. Plan 0011 still sits in
  `ready/` on `main` but #119 completes and moves it, so it was not re-executed. **Measured, not
  guessed:** three embedding variants were scored against hand-labelled same/different topic
  pairs on the real corpus. Topic-only merged Tesla with Alibaba valuation, and claims-only
  merged "stock market" into "Fed policy"; only the topic+claims blend got all pairs right.
  **The held-out check overturned the first threshold.** 0.60 was the conservative edge of the
  plateau on the first 22 pairs; ten more, labelled *before* seeing results, split "Ant Group
  IPO" from "Ant Group regulation" at 0.60, and only 0.45–0.50 score all 32. Default moved to
  0.50 rather than dropping the label; subjects are now topic *areas* (oil + natural gas;
  inflation + deflation), flagged for the owner. The pairs live in `eval/positions_pairs.json`,
  `make positions ARGS=--sweep` re-runs the measurement, and a guard fails if the shipped
  artifact breaks a pair. **Mutation-tested: 25/25 caught**; the first pass left two survivors
  (the blend and cosine normalization were unpinned), and a third was an equivalent mutant
  exposing a dead guard, deleted. Average linkage is incremental (0.7s vs 163s for the naive
  loop). Not in the dashboard or the weekly refresh yet — #121 owns that wiring.

### 2026-10-02 — training — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/124
- Source: roadmap:#54
- Summary: DAPT dataset (first slice of #54): `make dapt-prep` stages his raw prose as `{"text"}` records on exactly the instruction split's articles (membership from `metadata.csv`, split by `prepare`'s own functions) behind a five-check gate. Real corpus: 483 train / 112 valid records, 335,602 Gemma tokens, 0 truncated, 0 new held-out 8-grams (318 already shared by both arms — his own reuse). No training run. Tally note: `main`'s log still lacks 09-21→09-24 and 09-26 (held by #119/#120), so §5b was tallied from PR metadata.

### 2026-10-03 — family — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/125
- Source: roadmap:#45 (first slice)
- Summary: The weekly column's compose/render core, `analysis/weekly_column.py`: `build_evidence_pack` (claims plus passages, one `[n]` per article), `compose` (grounded T2 prompt, with gate feedback for retries), and `render_html` (record rendered from the tally, refuses unresolved markers). No CLI or runner until the #46 gate exists. Live on the real inflation position: 7/7 quotes were verbatim **once whitespace is ignored**, because the corpus has glued words (`caseagainstan`). #46's matcher must therefore drop whitespace, not just collapse it. Mutation testing: 26/26 caught. Plan 0011 is skipped as done in #119. §5b was tallied from PR metadata (`main`'s log still lacks 09-21→09-24 and 09-26).

### 2026-10-04 — infra — ready-for-review
- PR: #126
- Source: roadmap:#63
- Summary: Roadmap **#63 (P2·S·infra)** — **unattended runs can no longer block on the HF hub
  when the weights are already on disk.** New `analysis/hub_offline.py` (pure): offline exactly
  when every model is *provably* cached (`refs/main` → a snapshot holding `config.json`, or a
  local dir — a half-finished download stays online so it resumes), an explicit
  `HF_HUB_OFFLINE`/`TRANSFORMERS_OFFLINE` always wins, and the hub timeouts are pinned otherwise.
  Wired into `voice_candidates._live_mlx` (applied *before* `mlx_lm` is imported, because
  `huggingface_hub` reads the flag once at import, and patches an already-imported hub) and
  `retrain_watch` (the `mlx_lm.lora` subprocess gets the env, keyed on the config's `model:`).
  **Live proof** against the real cache: mlx_lm's own `_download` on the cached gemma-4-e4b
  opened **1** hub socket without the fix and **0** with it, resolving the same snapshot.
  Mutation pass: **11/11** mutants of the policy killed. **Category tally note:** `main`'s log
  stops at 09-25 because 09-27…10-03 sit in unmerged PRs (#119–#125), so the tally was taken
  from those PR bodies. Scraper (last worked 08-23) and docs have no unstarted items, and the
  dashboard items are all done, so infra (09-29) was next. **A mishap, disclosed:** the first
  red draft of the pipeline test monkeypatched `_default_step`, missed the seam (bound as a
  default argument), and **really ran** `prepare` + `preflight` + `mlx_lm.lora` against a fake
  model. lora died at load (no adapters written), but `prepare` regenerated the gitignored
  `data/training/*`. The split is a stable slug hash, so it is byte-equivalent to a normal
  `make training`. The test now fakes `subprocess.call` itself. The 35-minute stall itself was
  not reproduced: why the hub's 10s default read timeout did not fire on a `CLOSE_WAIT` socket
  is still unexplained, which is why going offline (no socket at all) is the fix, not a timeout.

### 2026-10-05 — docs — skipped
- PR: skipped
- Source: none (§2 backlog stand-down)
- Summary: **Stood down: 8 open `daily/*` PRs (#119–#126), at the §2 threshold.** `main` is
  green (latest run on #115's merge: success), so there was no §1.5 trunk fix to make. One of
  the eight, **#119** (plan 0011 step 5), is no longer a draft, so it looks like the owner
  marked it ready. It still counts because §2's command counts every open `daily/*` PR. If
  #119 merges, the count drops to 7 and tomorrow's run picks up work again. **Note for whoever
  merges:** `main`'s run history stops at 09-25. The entries for 09-27 through 10-04 live only
  on the unmerged branches (#119–#126), so this entry sits directly after 09-25 here. When those
  PRs land, resolve any conflict in this file by **keeping both sides**, ordered by date.

### 2026-10-06 — docs — skipped
- PR: skipped
- Source: none (§2 backlog stand-down)
- Summary: **Stood down: 8 open `daily/*` PRs (#119–#126), at the §2 threshold. This is the second
  skip in a row.** `main` is green (latest run on #115's merge: success) and unchanged since
  yesterday, so there was no §1.5 trunk fix. All eight are green in CI, `MERGEABLE`, and carry
  `**Status:** ready-for-review`. None is `in-progress`, so §3 had nothing to resume or flag as
  stale. Seven are still drafts (#120–#126) and need `gh pr ready <n>` before GitHub will merge
  them. #119 is already un-drafted. Merging any one of them drops the count to 7 and restarts
  the daily work. **Note for whoever merges:** like yesterday's (`daily/2026-10-05-skipped`),
  this entry sits directly after 09-25 because the 09-27 to 10-05 entries live only on unmerged
  branches. Resolve any conflict in this file by **keeping both sides**, ordered by date.

### 2026-10-07 — docs — skipped
- PR: skipped
- Source: none (§2 backlog stand-down)
- Summary: **Stood down: 8 open `daily/*` PRs (#119–#126), at the §2 threshold. This is the third
  skip in a row.** Nothing has changed since 10-05. `main` is still green (latest run on #115's
  merge `dc3dc34`: success) and has had no new commits, so §1.5 had no trunk fix to make.
  All eight PRs are green in CI, `MERGEABLE`, and carry `**Status:** ready-for-review`. None is
  `in-progress`, so §3 had nothing to resume. #120–#126 are still drafts and need
  `gh pr ready <n>` before they can merge. #119 is already un-drafted. Merging any one restarts
  daily work, and plan `0011` is still waiting in `plans/ready/`. **Note for whoever merges:**
  this entry sits directly after 09-25 for the same reason as the 10-05 and 10-06 skip entries.
  The 09-27 to 10-04 entries live only on unmerged branches. Resolve any conflict here by
  **keeping both sides**, ordered by date.

### 2026-10-08 — docs — skipped
- PR: skipped
- Source: none (§2 backlog stand-down)
- Summary: **Stood down: 8 open `daily/*` PRs (#119–#126), at the §2 threshold. This is the fourth
  skip in a row.** Nothing has changed since 10-05. `main` is still green (latest run on #115's
  merge `dc3dc34`: success) with no new commits, so §1.5 had no trunk fix to make. All eight PRs
  were re-checked tonight: green in CI, `MERGEABLE`, `**Status:** ready-for-review`, none
  `in-progress`. #120–#126 are still drafts and need `gh pr ready <n>` before they can merge.
  #119 is already un-drafted. Merging any one of them restarts daily work. **Housekeeping for the
  owner:** four `[skipped]` branches (`daily/2026-10-05`…`10-08-skipped`) now hold one log entry
  each, along with three older ones from 08-25 to 08-27. When the open PRs land, fold the four
  entries into `main` in date order after 10-04, keeping both sides, and delete the branches.

### 2026-10-09 — docs — skipped
- PR: skipped
- Source: none (§2 backlog stand-down)
- Summary: **Stood down: 8 open `daily/*` PRs (#119–#126), at the §2 threshold. Fifth skip in a
  row (10-05 → 10-09).** Nothing has changed since 10-05. `main` is green (latest run on `dc3dc34`,
  #115's merge: success) and has no new commits. All eight PRs were re-checked tonight: CI
  `SUCCESS`, `MERGEABLE`, `**Status:** ready-for-review`, none `in-progress`, so §3 had nothing to
  resume or mark stale. #120–#126 are still drafts and need `gh pr ready <n>` before they can
  merge. #119 is already un-drafted. Merging any one of them restarts daily work. **Housekeeping:**
  five skip branches (`daily/2026-10-05`…`10-09-skipped`) each hold one log entry that `main`
  doesn't have. Fold them in after 10-04 in date order, keeping both sides, then delete the
  branches. The 08-25…08-27 skip branches are older leftovers.

### 2026-10-10 — docs — skipped
- PR: skipped
- Source: none (§2 backlog stand-down)
- Summary: **Stood down: 8 open `daily/*` PRs (#119–#126), at the §2 threshold. Sixth skip in a
  row (10-05 → 10-10).** Nothing has changed since 10-05. `main` is green (latest run on `dc3dc34`,
  #115's merge: success) and has no new commits. All eight PRs were re-checked tonight: CI
  `SUCCESS`, `MERGEABLE`, `**Status:** ready-for-review`, none `in-progress`, so §3 had nothing to
  resume or mark stale. #120–#126 are still drafts and need `gh pr ready <n>` before they can
  merge. #119 is already un-drafted. Merging any one of them restarts daily work. **Housekeeping:**
  six skip branches (`daily/2026-10-05`…`10-10-skipped`) each hold one log entry that `main`
  doesn't have. Fold them in after 10-04 in date order, keeping both sides, then delete the
  branches.

### 2026-10-11 — docs — skipped
- PR: skipped
- Source: none (§2 backlog stand-down)
- Summary: **Stood down: 8 open `daily/*` PRs (#119–#126), at the §2 threshold. Seventh skip in
  a row (10-05 → 10-11).** Nothing has changed since 10-05. `main` is green (latest run on
  `dc3dc34`: success) and has no new commits. All eight PRs were re-checked tonight: CI `SUCCESS`,
  `MERGEABLE`, `**Status:** ready-for-review`, none `in-progress`. #120–#126 are still drafts and
  need `gh pr ready <n>` before they can merge. #119 is already un-drafted. Merging any one
  restarts daily work. **Housekeeping:** seven skip branches (`daily/2026-10-05`…`10-11-skipped`)
  each hold one log entry that `main` doesn't have. Fold them in after 10-04 in date order,
  keeping both sides, then delete the branches.

### 2026-10-12 — docs — skipped
- PR: skipped
- Source: none (§2 backlog stand-down)
- Summary: **Stood down: 8 open `daily/*` PRs (#119–#126), at the §2 threshold. Eighth skip in
  a row (10-05 → 10-12).** Nothing has changed since 10-05. `main` is green (latest run on
  `dc3dc34`: success) and has no new commits. All eight PRs were re-checked tonight: CI `SUCCESS`,
  `MERGEABLE`, `**Status:** ready-for-review`, none `in-progress`. #120–#126 are still drafts and
  need `gh pr ready <n>` before they can merge. #119 is already un-drafted. Merging any one
  restarts daily work. **Housekeeping:** eight skip branches (`daily/2026-10-05`…`10-12-skipped`)
  each hold one log entry that `main` doesn't have. Fold them in after 10-04 in date order,
  keeping both sides, then delete the branches.

### 2026-10-13 — docs — skipped
- PR: skipped
- Source: none (§2 backlog stand-down)
- Summary: **Stood down: 8 open `daily/*` PRs (#119–#126), at the §2 threshold. Ninth skip in
  a row (10-05 → 10-13).** Nothing has changed since 10-05. `main` is green (latest run on
  `dc3dc34`: success) and has no new commits. All eight PRs were re-checked tonight: CI `SUCCESS`,
  `MERGEABLE`, `**Status:** ready-for-review`, none `in-progress`. #120–#126 are still drafts and
  need `gh pr ready <n>` before they can merge. #119 is already un-drafted. Merging any one
  restarts daily work. **Housekeeping:** nine skip branches (`daily/2026-10-05`…`10-13-skipped`)
  each hold one log entry that `main` doesn't have. Fold them in after 10-04 in date order,
  keeping both sides, then delete the branches.

### 2026-10-14 — docs — skipped
- PR: skipped
- Source: none (§2 backlog stand-down)
- Summary: **Stood down: 8 open `daily/*` PRs (#119–#126), at the §2 threshold. Tenth skip in
  a row (10-05 → 10-14).** Nothing has changed since 10-05. `main` is green (latest run on
  `dc3dc34`: success) and has no new commits. All eight PRs were re-checked tonight: CI `SUCCESS`,
  `MERGEABLE`, `**Status:** ready-for-review`, none `in-progress`. #120–#126 are still drafts and
  need `gh pr ready <n>` before they can merge. #119 is already un-drafted. Merging any one
  restarts daily work. **Housekeeping:** ten skip branches (`daily/2026-10-05`…`10-14-skipped`)
  each hold one log entry that `main` doesn't have. Fold them in after 10-04 in date order,
  keeping both sides, then delete the branches.

### 2026-10-15 — docs — skipped
- PR: skipped
- Source: none (§2 backlog stand-down)
- Summary: **Stood down: 8 open `daily/*` PRs (#119–#126), at the §2 threshold. Eleventh skip in
  a row (10-05 → 10-15).** No change since 10-05. `main` is green (latest run on `dc3dc34`:
  success) and has no new commits. All eight PRs were re-checked tonight: CI `SUCCESS`,
  `MERGEABLE`, `**Status:** ready-for-review`, none `in-progress`, so there is nothing to resume.
  #120–#126 are still drafts and need `gh pr ready <n>` before they can merge. #119 is already
  un-drafted. Merging any one restarts daily work. **Housekeeping:** eleven skip branches
  (`daily/2026-10-05`…`10-15-skipped`) each hold one log entry that `main` doesn't have. Fold
  them in after 10-04 in date order, keeping both sides, then delete the branches.

### 2026-10-16 — docs — skipped
- PR: skipped
- Source: none (§2 backlog stand-down)
- Summary: **Stood down: 8 open `daily/*` PRs (#119–#126), at the §2 threshold. Twelfth skip in
  a row (10-05 → 10-16).** No change since 10-05. `main` is green (latest run on `dc3dc34`:
  success) and has no new commits. All eight PRs were re-checked tonight: CI `SUCCESS`,
  `MERGEABLE`, `**Status:** ready-for-review`, none `in-progress`, so there is nothing to resume.
  #120–#126 are still drafts, so each needs `gh pr ready <n>` before it can merge. #119 is
  already un-drafted. Merging any one restarts daily work, starting with
  `plans/ready/0011-operator-console.md` (still in the hot path). **Housekeeping:** twelve skip
  branches (`daily/2026-10-05`…`10-16-skipped`) each hold one log entry that `main` doesn't have.
  Fold them in after 10-04 in date order, keeping both sides, then delete the branches.

### 2026-10-17 — docs — skipped
- PR: skipped
- Source: none (§2 backlog stand-down)
- Summary: **Stood down: 8 open `daily/*` PRs (#119–#126), at the §2 threshold. Thirteenth skip
  in a row (10-05 → 10-17).** Nothing has changed since 10-05. `main` is green (latest run on
  `dc3dc34`: success) and has no new commits. All eight PRs were re-checked tonight: CI `SUCCESS`,
  `MERGEABLE`, `**Status:** ready-for-review`, none `in-progress`, so there is nothing to resume.
  #120–#126 are still drafts and each needs `gh pr ready <n>` before it can merge. #119 is
  already un-drafted. Merging any one restarts daily work, starting with
  `plans/ready/0011-operator-console.md`. **Housekeeping:** thirteen skip branches
  (`daily/2026-10-05`…`10-17-skipped`) each hold one log entry that `main` doesn't have. Fold them
  in after 10-04 in date order, keeping both sides, then delete the branches.

### 2026-12-13 — ingest — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/134
- Source: roadmap:#33
- Summary: Stdlib `.docx` ingest handler (`ingest/handlers/docx.py`, 32 tests). Runs are rejoined
  without separators, tracked changes resolve as accepted, field codes and the duplicate
  text-box fallback are skipped, `docProps/core.xml` supplies title/author/date, and OLE
  (password-protected or legacy `.doc`) files are refused at zero confidence. Also tried on a
  real `textutil`-written `.docx`. **Cold-path note:** the bottom 7 entries are all `docs`
  skips (10-11 → 10-17), and the log has no entries from 10-18 to 12-12 (no builder runs
  while #119–#126 waited). The tally was therefore taken over real work: ingest was the least
  recent category (09-30) with an actionable item. Scraper and docs had none on `main`'s
  roadmap. #66 is covered by #132's plan.

### 2026-12-14 — infra — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/135
- Source: plan:ready/2026-12-01-context-safe-llm-batches
- Summary: Context-safe local-LLM batches (roadmap #64), both nights of the plan in one run.
  A live probe confirmed both hypotheses. (A) A 5-article psychoprofile batch (~12.5k est.
  tokens) is served by the T2 fallback `gemma4:e4b`, which keeps only ~2,048 tokens, so the
  model never saw the instructions. `gemma4:12b-it-qat` serves ≤~3.4k real tokens. (B) A
  15-claim verdict batch stops at `finish_reason=length`. New `analysis/llm_batching.py`
  (`pack`, `extract_json`). Psychoprofile batches fit 3,000 est. tokens (not the plan's
  6,000, which the probe showed still overflows), with the task after the articles, a
  half-size retry and `failed_batches`. Predictions use the same layout and parser and log
  `finish_reason`. After the change, 3/3 real map batches parse on 12b. Follow-ups: the
  reduce prompt (~150k chars) overflows the same way, and verdict cut-offs need plan
  2026-12-02's split-and-retry.

### 2026-12-15 — infra — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/136
- Source: plan:ready/2026-12-02-incremental-prediction-verdicts
- Summary: Incremental prediction verdicts (roadmap #65). `_run_verdicts` judges only claims
  with no `llm_verdict` and `pending` ones whose `llm_verdict_at` is 28+ days old. Settled
  verdicts are carried, and unstamped legacy ones count as judged today. Over a copy of the
  live `predictions.json`, the next weekly makes 2 verdict calls (the 30 never-judged claims)
  instead of 43, and the run after makes 0. Unparseable batches are halved down to single
  claims, and cut-off replies re-ask only the rest. Added `--rejudge-all`. A fresh-context
  review found four real problems, each now fixed with a test that failed first: a conductor
  error discarded the whole pass; a bare-object reply to a single claim wasn't read; curly
  quotes broke matching (14 of the 30 never-judged claims have them); a datetime stamp froze
  a pending claim. **Env note:** `/usr/bin/git` fails on an unaccepted Xcode license tonight.
  This run used `DEVELOPER_DIR=/Library/Developer/CommandLineTools`. The owner should run
  `sudo xcodebuild -license accept`, or the weekly job's git steps may fail too.

### 2026-12-17 — ingest — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/137
- Source: plan:ready/2026-12-03-ingest-accept-writes-raw
- Summary: Accepting an ingest item now writes one raw JSON per document plus a manifest entry
  with `file` (roadmap #66), so `load_articles` and training see accepted material. Slugs are
  `<id>` for one document and `<id>-NN` otherwise. Each entry hashes its own body, which keeps
  repeat accepts idempotent and `manifest-check` clean. Raw files are written exclusively and
  first, and the manifest is written last and atomically, with rollback. A real two-chapter
  `.epub` goes inbox → corpus → loaded and trainable in a test. The fresh review found three
  Important issues, all fixed with tests that failed first. (1) A killed process left orphans
  that blocked re-accept; they are now adopted. (2) Free-text reviewer dates would crash
  `themes`; dates must now be ISO. (3) `psychoprofile --remote` had no privacy guard, and
  private documents can now reach it; it now runs `assert_remote_allowed`. The live manifest
  has 0 ingest entries, so there is nothing to backfill. Follow-ups (minor): concurrent
  console accepts can lose an entry (no lock), and a no-op accept doesn't report "0 added".

### 2026-12-18 — analysis — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/138
- Source: plan:ready/2026-12-04-citation-verifier-gate
- Summary: Citation gate (roadmap #46). New `analysis/citation_gate.py`: `verify(column, pack,
  *, article_text)` fails closed on an empty column, an unknown `[n]`, a paragraph with no
  marker, unbalanced quote marks, an unreadable source, or a 4+-word quote not verbatim in a
  cited article. Uncited sources only warn. `normalize_for_match` drops whitespace and every
  kind of quote mark, applies NFKC, case-folds and unifies dashes. A probe over the raw corpus
  found the plan's normalization alone failed 5/60 genuine spans on inner quotes (`against
  “phantom billing”`). After the fix, 930/930 genuine spans pass and 930/930 one-word
  mutations are caught. `weekly_column.compose_verified` retries with the gate's errors and
  raises `UnverifiedColumn`. Mutation pass: 17/17 mutants killed. #137 (plan 2026-12-03) is
  with the owner (`needs-owner`), so it was skipped as in flight.

### 2026-12-19 — analysis — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/139
- Source: plan:ready/2026-12-05-weekly-subject-selection
- Summary: Subject selection (roadmap #44), both nights of the plan in one run. `positions` joins
  `DERIVED_MODULES` (upstream `predictions.json`). New `analysis/subject_selection.py`:
  `select(headlines, positions, *, embed, today)` scores match × depth × coverage × recency and
  returns `None` ("nothing this week") under `MIN_SCORE` 0.20. Calibrating live on 34 headlines
  (11 past On This Day matches + today's feeds) showed raw cosine makes deep subjects hubs
  (`fed-policy` 0.44–0.55 on everything). Fixed with a centred max-claim match: off-topic ≤ 0.128,
  6/6 above 0.20 on the right subject. Today's live pick: `china-economy` for "China Fends Off
  Another Push to Curb Its Cheap Exports" (0.255). A fresh-context review found 4 gaps (recency
  date untested, non-list `.json`, `#`-led headlines, feed outage read as a quiet week), all
  fixed. Each fix has a test that failed first, or a mutation that test catches. #137 is
  still with the owner (`needs-owner`).

### 2026-12-20 — family — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/140
- Source: roadmap:#45
- Summary: Weekly column runner (`analysis/weekly_column_run.py`, `make weekly-column`). It
  chains select → pack → `compose_verified` → render. Nothing this week exits 0 with no
  email. Unverified exits 3 and writes a failure record, with nothing rendered. Verified writes
  `weekly_column_<date>.{html,json}`. No headlines exits 2. Every outcome logs one record, and
  the `weekly-column` delivery kind drafts only the email that the newest record names as
  verified. `make send-weekly-column` is the D9 dry run. A fresh-context review found that a
  failed or quiet week still offered last week's column, and that a backfill could pair one
  week's subject with another week's body. Both are fixed, with 8 tests that failed first.
  The first live end-to-end run (scratch data copies, T2) verified on its first draft in 73 s:
  `china-economy` for the China exports headline. Retrieving on the headline alone pulled in
  three off-topic oil/inflation sources (#56 follow-up). Mutation pass: 18/18 killed. Category
  choice: no plans or pins; the last 7 entries had no training/family/dashboard/scraper work;
  training's P1 #62 is gated (`retrain-check`: not due, +11k of 25k tokens), so family #45.

### 2026-12-21 — docs — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/141
- Source: roadmap:#67
- Summary: Subject profile, not literals. New `subjects/george-calhoun.json` (name, outlet,
  role, topics, entity alias groups) and `analysis/subject.py` (`load_subject`, fails loud on
  missing, unknown or blank keys; `$DIGITAL_DAD_SUBJECT` picks another file). The psychoprofile
  map/reduce prompts and `.md` heading, the predictions extract/verdict prompts,
  `weekly_column.DEFAULT_AUTHOR` and `entity_aliases.ALIASES` read it. For Dad, every prompt
  is byte-identical to `main`: sha256 values were captured before any code changed and are
  pinned in `tests/test_subject.py`. The alias dict equals main's literal. A second subject
  renders with no Calhoun or Forbes. A fresh-context review confirmed identity by diffing old
  against new renders. It found three gaps (no way to choose another subject, unreachable
  variants or non-fixed-point canonicals loading silently, and same-canonical duplicates
  rejected), all fixed with tests that failed first. Mutation pass: every mutant killed, the
  last after its import-time test was added. Still literal: pronouns ("he", "his"). Category
  choice: no plans or pins; scraper and dashboard have no items; docs was last really worked
  on 09-23 (training on 10-02), and training's P1 #62 stays gated.

### 2026-12-22 — training — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/142
- Source: roadmap:#55
- Summary: Synthetic preference pairs, first slice. New `training/preference.py` (`make
  preference-prep`) builds `{"prompt", "chosen", "rejected"}` pairs. `chosen` is his
  remainder after the opening sentence, and `rejected` is a tier-1 bland rewrite of the same
  remainder. Replies are refused for length (0.75–1.33×, one retry), near-copies and lost
  figures. The preflight refuses a set whose mean length ratio leaves 0.9–1.1 (DPO length
  bias). Rewrites are cached, so `--limit` builds across nights. `dapt.load_split_bodies` now
  gives all three objectives one split, and DAPT staging is byte-identical on the live corpus.
  Live: 1,915 passages at 19.7 s each (≈10.5 h full build). 20 tried, 9 kept, mean ratio
  0.826, so the gate refused: the rewrite prompt's length control is the next slice. A live
  reply's bolded title is now stripped. Category choice: no plans or pins; training was the
  only category absent from the last 7 entries; #62 is gated (+11k of 25k tokens), #41 needs
  a second modality, #54 and #52 need the owner, and #61 is parked, so #55.

### 2026-12-23 — infra — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/143
- Source: roadmap:#68
- Summary: Psychoprofile map cache. New `psychoprofile.MapCache` (gitignored JSONL) stores one
  parsed analysis per article. The key is sha256 of the version, tier, `MAP_HEADER` (subject),
  `MAP_TASK` and the article's trimmed block, and only uncached articles are batched. Live
  corpus: 186 articles = 186 map batches since #64; one new article, newest or mid-corpus, is
  now 1 call. A live T2 smoke on two real articles made 1 call (49 s), then 0 calls with
  identical analyses. A fresh-context review found 4 real gaps, all fixed with tests that
  failed first. (1) A bare object's nested list, or a reordered reply, passed the count check
  and was cached; caching now needs every task key and a matching title. (2) `gemma4:e4b`
  fallback replies were cached; now they never are. (3) Non-dict lines crashed the load.
  (4) A torn last line swallowed the next entry. Mutation pass: 19/19 killed. Noticed: the
  corpus's shortest "article" is titled `George Calhoun` with no date (an author page?).
  Category choice: no plans or pins. Scraper and dashboard have no items, and infra was the
  least recently worked category (12-15). #64 and #65 shipped (#135, #136), leaving #68.

### 2026-12-24 — ingest — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/144
- Source: roadmap:#49
- Summary: Source discovery, slice 49a (books). New `ingest/discovery.py` (`make
  discover-sources`) proposes and never acquires. Candidate records `{title, kind, url,
  evidence, confidence, how_to_obtain}` go into `data/ingest/candidates/`, deduped against
  the manifest, the pending ingest queue and earlier candidates (id, title or URL). A
  reviewer's `status` edit is never overwritten, and files are hard-linked into place, so a
  failed write leaves nothing. Books come from Open Library's catalogue search (metadata only)
  for the subject profile's name. Confidence is 0.8 when a whole profile topic appears, else
  0.5 with a namesake warning. A fresh-context review found 2 Important and 8 minor gaps, all
  fixed with tests that failed first. A dismissed book came back when the catalogue reordered
  duplicate works, and "force" substring-matched "Air Force". Mutation pass: 43/43 killed.
  **Re-scoped from 49e:** tonight's live coverage audit found 184/184 Forbes articles present,
  and its Wayback CDX source is one the scraper already uses, so it cannot show what the
  scraper missed. The live book search for Dad was not run from this session (it sends his
  name to openlibrary.org); the owner runs `make discover-sources ARGS=--dry-run`. Category
  choice: no plans or pins; ingest was the least recent category with items (12-17). #36
  (OCR) is blocked because no OCR engine is installed (no tesseract, PIL or pyobjc).

### 2026-12-25 — analysis — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/146
- Source: roadmap:#56
- Summary: Better retrieval, first slice, and a broken-retrieval find. A probe of dense vs
  BM25 on the 13 gold queries gave dense MRR 0.024. Root cause: the conductor serves
  `nomic-embed-text` for `sbert-mpnet-v2` requests (embed fallback chain, same 768 dims), so
  every live query since about 12-16 (the conductor process start, under Xcode's Python 3.9)
  was ranked against the 12-06 sbert index from another vector space. A fresh vector of an
  article has cosine ~0.0 with its own stored row. This affected Ask Dad, rag_eval,
  weekly-column retrieval and On This Day. Python and dashboard embed paths now raise
  `EmbedderMismatch` on a served-model mismatch, with tests that failed first, including a
  node test of the template's real `_fetchQueryEmbedding`. The owner was alerted
  (fleet-alert): fix the conductor. New `analysis/hybrid_retrieval.py` (BM25 + RRF, 25 tests)
  and `make retrieval-compare`. Measured in one space (nomic for corpus and queries): dense
  0.859, BM25 0.833, hybrid 0.923 MRR, 2/0/11 vs dense, p=0.5. That is inconclusive, so
  production is unchanged. The gold set is too easy (dense hits rank 1 on 10/13) to separate
  the arms. Next slices: harder gold queries, then wire hybrid if it wins. Category choice: no
  plans or pins; scraper and dashboard have no items; analysis was the least recent (12-19).

### 2026-12-26 — family — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/147
- Source: roadmap:#45
- Summary: Evidence-pack relevance gate for the weekly column (the 12-20 follow-up: a
  headline-only query pulled oil and inflation pieces into a China column). New
  `analysis/pack_relevance.py` gives a centred-centroid score from the sbert article index on
  disk (no conductor). `build_evidence_pack(relevance=)` drops a passage-only source under
  `MIN_RELEVANCE` 0.10 or with no score. Claim articles are always kept. Drops are recorded in
  the pack and the run record, never prompted. The runner builds the scorer lazily, in the
  run and the dry run. Calibrated live: leave-one-out recall 0.86, and the 12-20 drift pieces
  score below 0. Lexical rules were tried first and rejected (≤0.70 recall). Live BM25 smoke:
  the China pack swaps three off-topic pieces for China articles, and the Fed and gas packs
  are unchanged. Noticed: the conductor still serves `nomic-embed-text` for `sbert-mpnet-v2`,
  so a live `make weekly-column` now stops at selection with `EmbedderMismatch` (correct, fail
  closed; the conductor fix is the owner's). Category choice: no plans or pins; the last 7
  entries are contiguous with the merged PRs. Scraper and dashboard have no items, and
  family was the least recent (12-20).

### 2026-12-27 — docs — ready-for-review
- PR: https://github.com/wcalhoun516/digital-dad/pull/148
- Source: roadmap:#67
- Summary: Subject profile, second slice: byline and author names. Two optional keys in
  `subjects/george-calhoun.json`. `byline_names` replaces the two hard-coded copies of his
  byline/bio names in the entity exclude sets (`entity_graph`, `contradictions`, and through
  them `entity_stance`). `author_names` replaces `_HIS_NAME = "calhoun"` in the `.docx`,
  `.epub` and `.pdf` ingest handlers (`Subject.is_author`, `ingest.extract.not_the_subject`).
  With a second subject's profile, every one of their books was filed `other` and kept out of
  training. A profile without `author_names` files everything `other` (fails closed). For
  Dad, nothing changes: the exclude sets are pinned to `main`'s literals, and the entity graph
  and contradictions built from the live corpus (190 articles) hash identically on `main` and
  the branch. Mutation pass: 9/9 killed. Still literal: pronouns, the training and Ask Dad
  persona prompts, page titles, and ingest's `"george"` authorship value (manifest schema, so
  the owner decides). Category choice: no plans or pins; the last 7 entries are contiguous
  with merged PRs #140–#147. Scraper and dashboard have no items, and docs was the least
  recent category (12-21).
