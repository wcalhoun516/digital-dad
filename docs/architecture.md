# Architecture

`digital-dad` is a four-stage pipeline — **scrape → analyze → synthesize → present** —
with persistent artifacts at each stage and a single LLM abstraction (the *conductor*)
underneath everything that needs a model.

```
Forbes / Wayback ──scrape──▶ data/raw/*.json ──analyze──▶ data/analysis/*.json
                                  │ manifest.json                    │
                                  │                                  ├─▶ viz ──▶ dashboard/index.html
                                  └──────training──▶ data/training/   └─▶ on_this_day ──▶ emails + Gmail draft
```

## 1. Scraper (`scraper/`)

Discovers and extracts Dr. Calhoun's Forbes columns. **Three-tier fallback** at every step
so a single source going down doesn't break ingestion.

- `__main__.py` — CLI (`python -m scraper`). `discover_urls()` tries Playwright → sitemap
  → Wayback CDX; `extract_article()` tries requests+BS4 → Playwright → Wayback snapshot.
  Updates `data/manifest.json` and writes one `data/raw/{slug}.json` per article.
- `wayback.py` — CDX query for archived `forbes.com/sites/georgecalhoun/*` URLs; extracts
  title/date/body from the latest snapshot. Rate-limited (5s for web.archive.org).
- `utils.py` — `RateLimiter` (per-domain delays), exponential-backoff retry, `slugify`,
  `is_article_url` (filters to `/sites/georgecalhoun/`, excludes `/amp/` + pagination).
- `forbes_requests.py` — Tier-2 requests+BS4 extraction. `extract_metadata()` adds richer
  per-article fields (roadmap #10: canonical URL, published/updated dates, section, bylines).
  `normalize_byline()` cleans a raw byline (drops a leading `By`/`By:` and a trailing
  `Contributor`/`Senior Contributor` role, comma- or glued-form); `byline` is the first
  distinct normalized author, with `byline_variants` kept raw for provenance and
  `bylines_normalized` the deduped clean list. See `scraper/README.md`.

**Manifest schema** (`data/manifest.json`): `{last_updated, total_articles, articles:[{slug,
title, date, url, tags, word_count, file, content_hash}]}`. `content_hash` is the MD5 of the
body — the basis for change detection.

## 1b. Ingest — Corpus II (`ingest/`)

A second, human-reviewed path into the corpus for non-Forbes material (books, course
materials, letters, email, talks):

```
data/inbox/ → make ingest → data/ingest/queue/ → make ingest-review → data/raw/ + manifest
                                                                  ↘ data/ingest/rejected/
```

Handlers are pure `(Path) -> ExtractResult` functions registered by extension in
`ingest/handlers/`, so adding a format is an isolated change. Core handlers are stdlib-only;
heavier formats live behind an opt-in `ingest` extra and degrade with a clear message rather
than crashing.

- `handlers/plaintext.py` — `.txt` / `.md`; a Markdown `# H1` becomes the title.
- `handlers/mail.py` — `.eml` / `.mbox` via stdlib `email` + `mailbox`. One document per
  message; `Subject` → title, `Date` → an exact date, `modality: email`, and `authorship:
  mixed` once a thread has more than one sender. Bodies prefer the `text/plain` part and pass
  through `strip_quoted_reply()`, which truncates at an `On … wrote:` attribution (Gmail
  hard-wraps these across lines), an `-----Original Message-----` block or a `--` signature,
  then drops `>` quoted lines — without it a thread counts the same sentence once per reply.
- `handlers/epub.py` — `.epub` via stdlib `zipfile` + `xml.etree` + `html.parser`, no
  dependency. One document per **spine** item (reading order comes from the spine, never from
  ZIP entry order), `modality: book`, Dublin Core `<metadata>` → title/date. Front and back
  matter — copyright pages, dedications, indexes, author bios, and anything under
  `MIN_CHAPTER_CHARS` — is dropped so it cannot pollute a voice fine-tune, and **every drop is
  a warning**; `ordinal` stays the spine position so the gap is visible. A book whose OPF
  author is not Calhoun is filed `authorship: other` with a loud warning, because an ebook of
  someone else's book must never enter as his voice. A DRM-protected file (an
  `META-INF/encryption.xml`, or unparseable XML) is **detected and refused** at zero
  confidence — there is no circumvention; the owner supplies a DRM-free copy.
- `handlers/pdf.py` — `.pdf` via **pypdf**, the first handler behind the `ingest` extra.
  `pypdf` is imported inside the handler, so without it `.pdf` stays registered and the file
  raises `MissingDependency`: `scan_inbox` counts it as skipped and `make ingest` prints the
  `pip install -e '.[ingest]'` hint — nothing is staged, so no empty placeholder outlives the
  install. One document per file; paragraphs come from pypdf's **layout** extraction (the
  plain mode drops the vertical gaps that separate them), wrapped lines are rejoined, and a
  bare folio on a page's first or last line is dropped. A page with no text layer is a scan:
  its number goes in a warning deferring it to OCR (#36) and confidence is the share of pages
  read — a fully scanned file stages at 0.0. Document info → title, author (not Calhoun, or
  absent → `authorship: other`) and the creation date, marked **approximate** because it
  dates the file, not the writing. The modality is flagged as a guess on every PDF. A
  permissions-only PDF (empty user password) opens normally; one that needs a password is
  refused, never guessed at.
- `handlers/docx.py` — `.docx` via stdlib `zipfile` + `xml.etree`, no dependency (the
  roadmap's `ingest` extra turned out unnecessary, as with `.epub`). The main part is the one
  `_rels/.rels` names; only `<w:t>` runs are prose. Runs are joined with **no** separator,
  because Word splits them mid-word wherever formatting changes; tabs and line breaks become
  spaces. Tracked changes resolve as if accepted (`<w:del>`/`<w:moveFrom>` dropped, a warning
  says so), field codes (`<w:instrText>`) are never read, and a text box's legacy
  `<mc:Fallback>` copy is skipped so it is not read twice. One document per file. Title comes
  from `docProps/core.xml`, then the first `Title`/`Heading1` paragraph, then the filename.
  Author and date follow the PDF rules: not Calhoun or absent means `authorship: other`, the
  creation date is **approximate**, and the modality is flagged as a guess. A file that is
  an OLE container (a password-protected `.docx`, or a legacy `.doc` renamed) is refused at
  zero confidence, never cracked.

`upload.py` is the single gate for material arriving over the network rather than being
copied into `data/inbox/` by hand. `sanitize_filename` **rejects** any name that is not a
bare filename instead of repairing it, and rejecting every path separator is what makes
traversal impossible — a name that cannot address a directory needs no `..` rule. The
extension allowlist is read from the live `HANDLERS` registry, so registering a handler is
the only edit needed to accept a new format. The size cap is applied to the payload, never
to a client-supplied length, and a colliding upload is written alongside the existing file
rather than over it.

**Extraction never modifies the corpus** — only `ingest-review` does, and only on a human
decision. Rejects keep their reason instead of being deleted, but they do not keep their
place: `quarantine` moves them to `data/ingest/rejected/`, a sibling of the queue directory
derived from it by `rejected_dir_for` rather than configured separately, so pointing anything
at a different queue moves its quarantine with it. Two things had to survive that move, and
both are load-bearing. **Dedup still reads the quarantine** — `data/inbox/` is never emptied,
so without it every `make ingest` would re-queue every file a human already rejected. And
**`apply_decision` still searches it**, so a second decision on a rejected item is reported as
the already-decided item it is (400) rather than as an id nobody has ever seen (404). Anything
that reports a *count* therefore reads `load_all`, not `load_queue`: the rejected total moved
directories, it did not stop existing.

`review.apply_decision(item_id, "accept" | "edit" | "reject")` is the **only** way a decision
reaches disk. It validates first and writes afterwards, so a refused decision leaves both the
queue item and the manifest untouched; it refuses an item that was already decided, which is
what stops a repeated call filing the same document into the corpus twice. `run_cli` is a
prompt loop around that one call, and the operator console will be an HTTP handler around the
same one — the front ends differ, the decision does not. `queue_view` renders the queue for a
front end **without** the document bodies: a book is tens of thousands of words that default
to `privacy: private`, and a listing has no reason to carry them.

One *source* can yield many *documents* (a book → one per chapter; an mbox → one per
message), all sharing a `source_id`, so every downstream analysis module keeps operating on
documents unchanged.

**Accepting writes corpus, not just a record** (plan 2026-12-03, roadmap #66). `accept_item`
writes one `data/raw/<slug>.json` per document, in the scraper's raw shape (`body` = the
document text, `source: "ingest"`, `url: ""`), and one manifest entry per document naming that
`file`, so `load_articles()` and `training.prepare` see it like any column. The raw directory
is `raw/` beside the manifest `apply_decision` was given, so the console and any tmp-dir test
need no separate setting. Slugs are the item id for a one-document item (which also takes the
reviewed item title), else `<id>-01`, `<id>-02` …, zero-padded to the document count. Each
entry's `content_hash` is the MD5 of its own body (what `backfill_hashes` would recompute), so
`make manifest-check` stays clean. The same hash makes accepting idempotent: a document whose
body is already in the corpus is skipped, which is also how a retry after a crash adds
nothing. Blank documents are dropped, and an item with no text at all is refused ("reject it
instead"). Writes never clobber: a taken raw file or slug refuses the whole accept before
anything is written. Raw files go first (opened exclusively) and the manifest last, replaced
atomically, and if that write fails `apply_decision` removes the raw files it just wrote.
A process killed between those writes leaves raw files no entry names; a re-accept adopts
one whose body is exactly the document's, rather than refusing it as a clobber. Provenance
stays on the manifest entry; the raw file carries only the scraped keys. Because accepted
documents now reach analysis, a reviewer's `date` must be ISO (`YYYY`, `YYYY-MM` or
`YYYY-MM-DD`; `themes` reads `date[5:7]` as a month), and `psychoprofile --remote` runs
`assert_remote_allowed` over every loaded article first, as `predictions` already did.

**Provenance block**, additive on each manifest entry: `{source_id, modality, authorship,
privacy, license, acquisition:{method, ref, at}, date_confidence}`. Named `provenance`, not
`source`, because `data/raw/*.json` already uses `source` for the acquisition channel
(`wayback`/`playwright`). Ingested items default to `privacy: private`; `authorship` is the
field Ask Dad must filter on, since only `george` is quotable as his thinking.
`data/inbox/` and `data/ingest/` are gitignored — private material is never committed.

**Source discovery proposes, it never acquires** (roadmap #49). `discovery.py` turns a
public listing into candidate records `{title, kind, url, evidence, confidence,
how_to_obtain}` and files them in their own review queue, `data/ingest/candidates/`, apart
from extracted material. `propose` sorts each candidate one of three ways:
- **In the corpus:** its title or URL is in the manifest, or in a *pending* ingest-queue item.
  Titles are compared letters and digits only. An item rejected at ingest review doesn't
  count, since a bad scan is not the book.
- **Already proposed:** a candidate file already has its id, title or URL. A reviewer's
  `status` edit (`wanted`, `dismissed`, `obtained`) therefore survives later runs, even when
  the catalogue lists the same book under another work.
- **Proposed:** neither of those. It is written to a temporary file and hard-linked into place.
  The link fails if the name is taken, so a file is never rewritten, and a failed write leaves
  nothing behind to block the source.

Slice 49a (`make discover-sources`) reads books from Open Library's search API, metadata
only, searching the subject profile's name with honorifics dropped:
- **Author match:** a record is kept only when an author matches on first and last name.
  Middle names and suffixes (`Jr.`, `PhD`) are ignored; initials alone are not enough.
- **Confidence:** 0.8 when every 4+-letter word of a profile topic appears as a whole word in
  the title or catalogue subjects. Otherwise 0.5, with a namesake warning. One generic word
  ("economic") is how a namesake looks on-topic.
- **Odd fields:** catalogue fields of the wrong type are read as empty, never crashed on.
- **Network:** the search is the module's one network call (`_fetch_json`, CLI only), and
  `--search-file` runs offline.
- **Refusals:** the CLI exits 2 when it cannot read the manifest (without it nothing dedupes)
  or the search. It reports how many records it read, how many name the subject, and whether
  `--limit` cut results off.

Obtaining a source stays a human putting a legitimately acquired file in `data/inbox/`. This
module never downloads, scrapes or circumvents.

## 2. Analysis (`analysis/`)

CLI: `python -m analysis [modules] [--dry-run] [--force] [--remote] [--verbose]`. Modules run in
order: `linguistic · themes · entities · psychoprofile · semantic_search · predictions ·
corpus_composition`, then the six **derived builders** (below).

**Logging** (`analysis/utils.py`): modules emit progress through a shared `log`
(`setup_logging()`, logger `digital-dad.analysis`, mirroring `scraper/utils.py`) rather than
`print`. `--verbose`/`-v` drops the level to DEBUG (e.g. themes' per-`k` silhouette scores).

**Subject profile** (`subject.py`, roadmap #67): who the archive is about is data, not prompt
literals. `load_subject(path=None) -> Subject` reads `$DIGITAL_DAD_SUBJECT` when it is set,
else `subjects/george-calhoun.json`.
It has four required keys, `name`, `outlet`, `role` and `topics`, and three optional ones:
an `entity_aliases` list of `{canonical, variants, note}` groups, `byline_names` and
`author_names`. A missing, unknown or blank key
raises `ValueError`, so a typo can't render a prompt with a hole in it. The same goes for a
variant claimed by two canonicals. The prompts that named him now render from it:
`psychoprofile.map_header` / `reduce_prompt` / `profile_md_head`,
`predictions.extract_prompt` / `verdict_prompt`, and `weekly_column.DEFAULT_AUTHOR`.
`entity_aliases.ALIASES` is the file's alias groups, flattened. `entity_aliases.check_aliases`
runs at import with `canonicalize`'s own normalization. A variant it could never look up
(padding, a leading "the", a possessive) or a canonical that is not a fixed point fails there,
for any subject's file. For the committed profile
everything is **byte-identical** to the literals it replaced, including the alias dict.
`tests/test_subject.py` pins sha256 values captured on `main` before the change. The corpus
fingerprint never sees prompt text, so an edit that changed a prompt would not trigger a re-run
of the outputs built from the old one. A second subject is a new file under `subjects/`,
selected with `DIGITAL_DAD_SUBJECT=subjects/<name>.json`.
`byline_names` are the subject's own byline and bio names. The entity extractor surfaces them,
and `entity_graph`, `entity_stance` and `contradictions` drop them, together with the
photo-credit furniture kept in code (`default_exclude(subject)`). `author_names` decide
ingest authorship. A `.docx`, `.epub` or `.pdf` whose author metadata contains one of them,
case-insensitively, is the subject's (`Subject.is_author`, called through
`ingest.extract.not_the_subject`). Any other author is filed `other`, and so is every document
when the list is empty, so a new subject's file fails closed. For Dad, the exclude sets equal
`main`'s literals, and the entity graph and contradictions built on the live corpus hash
identically before and after. Still literal: the prompts' pronouns ("he", "his"), the training
and Ask Dad persona prompts (`training/prepare.SYSTEM_PROMPT`, `rag_eval._GEN_SYSTEM`, the
dashboard's), the HTML titles of the anthology, year-in-review and On This Day pages, and
ingest's default authorship value `"george"`, which is a manifest schema value.

**Corpus fingerprinting** (`__main__.py`): an MD5 over all article slugs + content_hashes.
Each completed module appends a line to `data/analysis/runs.jsonl` with the fingerprint it
ran against; on the next run a module is **skipped if the fingerprint is unchanged** (unless
`--force`). This is what makes the weekly cron cheap.

**Derived builders** (`DERIVED_MODULES` in `__main__.py`, roadmap #47): `intellectual_arc`,
`reading_room`, `calhoun_isms` (read `themes.json`) and `entity_graph`, `entity_stance`,
`contradictions` (read `entities.json`). Pure/offline views over the primary outputs, run after
all of them with their CLI defaults, so `make analyze` — and therefore the weekly cron — keeps
their tabs as fresh as their neighbours'. Until then they ran only by hand and sat 3–7 weeks
stale. Two rules differ from the primary modules:

- **Gated on their inputs, not the corpus alone.** Each logs an `inputs_fingerprint` — an MD5
  over the corpus fingerprint plus the bytes of its upstream JSON — and skips only when that
  matches. `themes.json`/`entities.json` get regenerated with the corpus unchanged (a `--force`
  re-cluster, boilerplate pruning), and a corpus-only gate would miss exactly that.
- **Crash-isolated.** One builder raising (including a missing upstream file) is logged, the
  others still run, nothing is recorded for it (so the next run retries), and the process exits
  1 — the weekly cron's per-step exit code then reads `failed`, not `ok`. `--dry-run` skips them.

Their `make <name>` targets remain for non-default `ARGS` (e.g. `make entity-graph ARGS="--top 60"`).

| Module | Output | What it does |
|--------|--------|--------------|
| `linguistic.py` | `linguistics.json` | Readability (Flesch-Kincaid, Gunning Fog), VADER sentiment, type-token + hapax ratios, distinctive words, sentence-length histogram. |
| `themes.py` | `themes.json` | TF-IDF + KMeans (k=4..10, silhouette-selected) clusters; quarter-binned topic timeline. |
| `entities.py` | `entities.json` | spaCy `en_core_web_sm` NER → top organizations & people by frequency + article spread. |
| `psychoprofile.py` | `psychoprofile.json` + `.md` | Map-reduce LLM analysis → narrative profile + 8 personality dimension scores. Map batches are packed under `PROMPT_TOKEN_BUDGET` (long articles trimmed) with the task after the articles. A reply that can't be parsed is retried once at half size, then goes to `failed_batches`, never to `per_article_analyses` or the reduce phase (see *Context-safe batches*, §3). Each article's parsed analysis is cached in `psychoprofile_map_cache.jsonl` (gitignored), so only new or edited articles are mapped (see *Psychoprofile map cache*, §3). Logs cost and cache hits/misses to `runs.jsonl`. |
| `semantic_search.py` | `embeddings.npy`, `embeddings_meta.json`, `embeddings.json` | sbert-mpnet-v2 (384-dim) embedding index; cached + corpus-hash busted; flattened export with snippets for the dashboard. |
| `predictions.py` | `predictions.json` | Two-pass: extract falsifiable claims per article, then optional batched LLM verdict (pending/vindicated/wrong/mixed/unfalsifiable). Both prompts put the task after the material. Replies are read with `extract_json`; one that still fails is logged at WARNING with its `finish_reason` and head/tail. Saves incrementally every 10 articles; resumable. Verdicts are incremental (plan 2026-12-02): only claims with no `llm_verdict`, and `pending` ones whose `llm_verdict_at` is ≥ `REJUDGE_PENDING_DAYS` (28) old, are sent; settled verdicts are carried and unstamped legacy ones count as judged on first sight. An unparseable batch is halved down to single claims; a cut-off one re-asks the unanswered tail. Logs `verdicts: judged N, carried M, failed K`. Full re-audit: `python -m analysis.predictions --rejudge-all`. |
| `corpus_composition.py` | `corpus_composition.json` | What the corpus is made of: items **and words** per `provenance.modality` and per `authorship`, plus how much of it the pipeline can actually read. Reads the *manifest*, not article bodies. Committed and text-free. |

**`corpus_composition.py` is the one module in the chain deliberately *not* fingerprint-skipped.**
The fingerprint is an MD5 over what `load_articles()` returns, and that skips manifest entries
naming no raw file. Until plan 2026-12-03 that was every accepted ingest item. Accepted
documents now have raw files, but a reviewer's provenance correction (modality, authorship)
still changes the panel without changing any body. It reads only the manifest, so running it
every time is free. `tests/test_corpus_composition.py` pins the reasoning.

Two measurement choices are load-bearing, because the obvious version of each misleads:

- **Words, not documents.** One ingested ebook is ~80k words — roughly the whole current
  corpus (roadmap #35) — so a document count would report an archive of columns while the
  tokens a model reads were mostly book. Items are shown; *shares* are word shares.
- **Manifest entries are deduped** via `dedupe_manifest_entries`, like the loader does. 23 of
  today's 204 entries are http/https twins naming the same raw file; counting them raw
  over-reports the corpus by 23 items and 37,728 words (11%).

The artifact carries no titles and no body text — only vocabulary names and counts — so it can
describe private letters without disclosing them, and is safe to commit.

**Sentence splitting (`linguistic.py`).** Everything the Linguistic Fingerprint reports —
`sentence_count`, average sentence length, Flesch-Kincaid, Gunning Fog and the histogram —
rests on `_split_sentences()`, so its two silent data losses biased all of them:

- A period before a capital is **not** always a boundary. `Ms. Lagarde`, `Prof. Calhoun`,
  `Federal Reserve Inc. Mark` and `Mont St. Michel` were each cut in two (122 bad splits on
  the corpus). `ABBREVIATIONS` — a curated, editable lexicon in the same spirit as
  `entity_aliases.py` — plus rules for single initials (`George W. Bush`) and dotted acronyms
  (`U.S.`, `J.P.`) now hold those sentences together.
- The old ≤10-character floor then **deleted** the orphaned halves (`Ms.`, `Prof.`) along with
  81 genuine one-word sentences (`Why?`, `Perhaps.`, `Wrong.`, `Trust me.`). The floor is now
  "contains a letter", so a stray numeral is still rejected but a retort is not. The splitter
  retains **331,049 of the corpus's 331,050 words**.

`sentence_length_histogram()` is a **complete partition** — its counts sum to the sentence
total. Bins are 5 words wide up to 100; the final bucket is open-ended and carries
`bin_end: null`, which the dashboard renders as a `100+` tick. Previously bins stopped at 100
and were half-open throughout, so the 53 longest sentences (up to 286 words) were counted in
no bin at all.

`utils.py` — shared `load_manifest()`, `load_articles()`, `clean_text()` (strips Forbes
boilerplate), `chunk_text()` (sentence-aware), `save_analysis()`.

`load_articles()` yields **one article per raw `file`** via `dedupe_manifest_entries()`. The
committed manifest still carries 23 duplicate-slug entries (199 entries → 176 distinct files;
see [`../scraper/README.md`](../scraper/README.md)), and without this every corpus-walking
builder re-read those 23 bodies and counted their sentences twice — 10.2% of the analyzed text
was duplicated. Builders therefore need no de-dup of their own. `training/prepare.py` walks
the manifest directly and applies the same helper for the same reason.

> Adding a module? See the runbook: [`runbooks/adding-an-analysis-module.md`](runbooks/adding-an-analysis-module.md).

`on_this_day.py` — not part of the default analyze chain; run via `make on-this-day`. Pulls
RSS headlines, embeds them, finds the best-matching archive article by cosine similarity,
generates a 2–3 sentence intro in Dr. Calhoun's voice (conductor T2), renders an HTML email
to `data/cron/emails/`, logs to `data/cron/on_this_day.jsonl`.

`entity_graph.py` — a derived builder (in `make analyze`; `make entity-graph` for custom ARGS). A pure/offline
**derived** artifact: reads `entities.json`'s `per_article` lists and emits `entity_graph.json`,
an undirected co-occurrence graph (nodes = people/orgs, edge weight = shared-article count).
Byline/photo-credit boilerplate is excluded by default (`--no-exclude` to keep it). Surface-form
variants are **canonicalized** first via `entity_aliases.py` — a small curated alias map (`the
Federal Reserve` / `Fed` / `Federal Reserve's` → `Federal Reserve`; `Powell` → `Jerome Powell`;
`Treasurys` → `Treasury`; `BLS` → `Bureau of Labor Statistics`) plus leading-"the"/possessive
stripping — so one subject stops splitting across nodes (`--no-aliases` to disable). Merging
happens per-article, so `article_count` stays a true distinct-article count. `entity_stance.py`
aliases too (`--no-aliases` to disable): it searches bodies with each *raw* surface name but groups
the results under the canonical id, de-duping sentences that name two variants so a sentence scores
once. No conductor/network. Surfaced in the dashboard's **Network** tab — a D3 force-directed graph
injected via `build_dashboard`'s `/*__ENTITY_GRAPH_DATA__*/` placeholder (empty-graph stub in
CI / fresh clones, prompting `make entity-graph`); it re-fits on viewport change like the other
pixel-sized chart tabs. (Roadmap #14.)

`entity_stance.py` — a derived builder (in `make analyze`; `make entity-stance` for custom ARGS). A pure/offline
**derived** artifact: joins `entities.json`'s `per_article` lists to the corpus bodies and emits
`entity_stance.json`, a per-entity **yearly stance trajectory** (mean tone of the sentences that
name an entity, per year) plus warming/cooling trend boards. The dashboard **Stance** tab
(`renderStance` in `template.html`, injected via `/*__ENTITY_STANCE_DATA__*/`) draws these as a
D3 multi-line chart with the trend boards alongside; CI / fresh clones inline an empty-graph stub
and the tab shows a `make entity-stance` prompt. Because nltk/VADER is absent here, tone is a
**transparent heuristic** — a small curated polarity lexicon scored per sentence with a light
negation flip — so it surfaces *trends*, not ground-truth sentiment. The artifact is text-free
(names/years/scores only), so it's committable like `entity_graph.json`. Same byline/photo-credit
exclusion. No conductor/network. (Roadmap #17.)

`hybrid_retrieval.py` — pure, stdlib+numpy **BM25** (`BM25Index`, title + whole body) and
**reciprocal-rank fusion** (`rrf_fuse`, `hybrid_rank`) of the dense cosine order with the BM25
matches (roadmap #56). Only documents that contain a query term enter the lexical list, so a query
with no word matches keeps the dense order. Not wired into production retrieval yet: see
`retrieval_compare.py`.

`retrieval_compare.py` — `make retrieval-compare`: dense vs BM25 vs hybrid on
`eval/embedding_queries.json`, reusing `embedding_compare`'s metrics, paired sign test and gated
verdict. It embeds the corpus **and** the queries fresh with one `--model`, never the stored index,
so the arms are always measured in one vector space. Writes `data/analysis/retrieval_compare.json`.

**Served-model guard.** `semantic_search.check_served_model` (used by `_embed_batch` and
`embedding_compare._live_embed`) and the dashboard's `_fetchQueryEmbedding` refuse an embeddings
response whose `model` is not the one requested (`EmbedderMismatch`). The conductor's embed
fallback answers `sbert-mpnet-v2` with `nomic-embed-text`, also 768-d, so without the guard live
queries were silently compared against the sbert index from another vector space (2026-12-25).

`embedding_compare.py` — the **embedding-model comparison harness** behind decision **D2** ("evaluate
alternatives before swapping the pinned `sbert-mpnet-v2`"). Run via `make embedding-compare`;
owner-gated on conductor reachability. Following `rag_eval`/`voice_eval`, the one networked seam —
`embed(model_id, texts)` — is injected, so the ranking + comparison math is pure and TDD'd offline.
It ranks the corpus per query with each candidate model and reports two things: **retrieval quality**
(precision@k / recall@k / MRR against the committed, text-free gold set `eval/embedding_queries.json`)
and **baseline agreement** (top-k overlap + Kendall-tau of each candidate's rankings vs. the pinned
model — the label-free "is it safe to swap?" number). Writes `data/analysis/embedding_compare.json`
(owner-run, not committed). The gold set's hand-authored `relevant_slugs` are guarded offline by
`make embedding-queries-check` (`python -m analysis.embedding_compare --check`): it validates every
slug against the committed `data/manifest.json` — no conductor, no embedding — so a typo'd / renamed
slug fails loudly instead of silently scoring 0 in a live pass. The same offline check also reports
whether the gold set is big enough to *decide* anything (`gold_set_power`): the sign test's p is
bounded below by the unanimous outcome, so a 5-query set bottoms out at 0.0625 and no comparison
against it could ever clear alpha=0.05. It says so, and names the number of labelled queries needed,
before you spend a live pass that embeds the whole corpus once per candidate model.

Because MRR moves in coarse steps on a small gold set, the summary does **not** treat the raw
`best_mrr_model` argmax as a result. Each record also carries `per_query` (the rank of the first
relevant hit per query, so a reviewer can see *which* queries moved) and, for every non-baseline
model, `paired` — wins/losses/ties against the baseline **on the same queries**, an exact two-sided
sign-test `p`, and `min_achievable_p`, the p a clean sweep of this many labelled queries could ever
reach. `aggregate()` turns those into a `verdict` (`candidate_better` / `baseline_retained` /
`inconclusive`, threshold `--alpha`, default 0.05) plus a plain-English `verdict_reason`. A
candidate must beat the baseline on **both** direction and significance; when the gold set is too
small for any outcome to clear alpha, the verdict says so rather than blaming the model. A
dashboard viz is still deferred. (Roadmap #27.)

`calhoun_isms.py` — a derived builder (in `make analyze`; `make calhoun-isms` for custom ARGS). A pure/offline
**derived** artifact: reads `themes.json`'s per-article theme assignments plus the corpus bodies,
scores every sentence for "quotability" with transparent heuristics (length band + aphoristic
markers like *always/never/no one*, minus attribution/newsy-digit penalties), and emits
`calhoun_isms.json` — the strongest aphorisms grouped by theme plus an overall board. Because the
artifact embeds short **body excerpts**, it is **git-ignored** (regenerate on demand), the same
posture as `reading_room.json`. Surfaced in the dashboard's **Calhoun-isms** tab (roadmap #16),
injected via `build_dashboard`'s `/*__CALHOUN_ISMS_DATA__*/` placeholder with an empty-board stub
in CI / fresh clones (prompting `make calhoun-isms`); each quote deep-links into the Raw Corpus tab
via the shared `deepLinkToCorpus()` helper. No conductor/network. (Roadmap #16.)

`intellectual_arc.py` — a derived builder (in `make analyze`; `make intellectual-arc` for custom ARGS). A
pure/offline **derived** artifact: bins `themes.json`'s clustered articles by calendar year and
emits `intellectual_arc.json` — each year's theme composition (per-cluster share + a dominant
theme), the consecutive year-over-year `shifts` (rising / fading / emergent / vanished + any
change of lead theme), an `overall` summary (most-grown / most-declined theme across the span,
first→last dominant), and a **deterministic** prose `narrative` assembled from those numbers
(no LLM). Thin in-progress years are flagged `partial` so they can't anchor the conclusion. The
artifact is text-free (theme labels/counts/shares only), so it's committable like
`entity_graph.json`. No conductor/network. Surfaced in the dashboard's **Intellectual Arc** tab
— the narrative + headline stats, a per-year stacked theme-composition bar chart (segment colors
reuse the shared `clusterColor()` palette, so a theme reads the same as on the Theme Map /
Timeline; click a legend theme to trace its band across every year), and year-over-year shift
cards — injected via `build_dashboard`'s `/*__INTELLECTUAL_ARC_DATA__*/` placeholder (empty-arc
stub in CI / fresh clones, prompting `make intellectual-arc`). (Roadmap #13.)

`contradictions.py` — a derived builder (in `make analyze`; `make contradictions` for custom ARGS). A
pure/offline **derived** artifact: reads `entities.json`'s frequent people/orgs plus the corpus
bodies, scores Dad's stance toward each subject sentence-by-sentence via a small transparent
polarity lexicon, and emits `contradictions.json` — subjects whose mean stance **reversed sign**
between his earlier vs. later writing, each with a representative early/late quote and a
`warmed`/`cooled` direction, sorted by swing. Because the artifact embeds **body excerpts**, it is
**git-ignored** (regenerate on demand), the same posture as `calhoun_isms.json` / `reading_room.json`.
Surfaced in the dashboard's **Second Thoughts** tab (roadmap #15): warmed/cooled cards pairing his
earliest vs. latest take, each quote deep-linking into the Raw Corpus via `deepLinkToCorpus()`,
plus a direction filter — injected via `build_dashboard`'s `/*__CONTRADICTIONS_DATA__*/` placeholder
with an empty-board stub in CI / fresh clones (prompting `make contradictions`). No conductor/network.
Like `entity_graph`/`entity_stance`, subjects are **canonicalized** through `entity_aliases.py`
(`--no-aliases` opts out), so one mind-change is a single row rather than one per spelling. Because
mention-matching is case-*sensitive* here (a proper-noun guard: "Jack" the person vs. "jack up"),
evidence is gathered under **every** raw spelling in a group and then de-duplicated on
`(slug, sentence)` — which also keeps the corpus's 23 duplicate slugs (see `scraper/README.md`) from
counting the same sentence twice. (Roadmap #15 × #14.)

`positions.py` — outside the default chain on purpose (it embeds through the conductor and
writes the tracked `positions.json`, so the weekly refresh would go online and rewrite it every
week); run via `make positions`. A **derived** artifact
over `predictions.json`: what he held to be true, grouped by subject. The ~600 adjudicated claims
sit under ~400 free-text topic strings ("Fed policy", "Fed policy errors", "monetary policy"…), so
it folds them into subjects and emits `positions.json` — one record per subject (`id`, `subject`,
`aliases`, dated and sourced `claims`, `span`, and a won/lost `record`), deepest first. Verdicts
resolve through `adjudicate.effective_verdict`, so a `make adjudicate` ruling outranks the LLM
guess exactly as on the Track Record tab. Grouping: `entity_aliases.canonicalize` first, then
**average-linkage** clustering (never single — it chains) of the *canonical topic* — never the
individual claim, so a topic is never split — embedded as topic **plus** the mean of its claims.
The blend and the 0.50 threshold were measured against the hand-labelled same/different topic
pairs in `eval/positions_pairs.json`. Each signal alone made a characteristic mistake, and 0.50 is
the conservative edge of the range that scores every pair. `make positions ARGS=--sweep`
re-runs that measurement, and a guard test fails if the shipped artifact breaks a labelled pair
(see the module docstring). The embedder is an injected seam, so tests run against fixed vectors;
live, it is the pinned `sbert-mpnet-v2` via the conductor — embeddings only, no LLM, no paid tier.
The artifact holds claim summaries already committed in `predictions.json`, so it is committed
too. Not yet in the dashboard; it is the subject unit the weekly column selects from (roadmap
#44–#46) and is meant for Ask Dad and year-in-review too. (Roadmap #43.)

`anthology.py` — a family keepsake, outside the default chain; run via `make anthology` (HTML +
JSON) or `make anthology-pdf` (adds the PDF). Pure/offline: reads `themes.json` + `predictions.json`
and assembles a "best of" — his vindicated **best calls** (most-committed first) and a **signature
piece** per dominant theme — rendered as a print-ready Georgia-serif HTML document with `@media print`
page breaks. `make anthology-pdf` turns that HTML into `anthology.pdf` via the `render_pdf(html, pdf)`
helper, whose default seam is headless Chromium (Playwright, already a dev dep); the browser call is
isolated behind that injectable seam so all orchestration stays offline-unit-tested (the same pattern
as `rag_eval`/`voice_eval`/`embedding_compare`), and it degrades to a clear `SKIP PDF` (leaving the
interim print-ready HTML) when no browser is present. The rendered `anthology.html`/`anthology.pdf`
are **git-ignored** build outputs (regenerate on demand). No conductor/network. (Roadmap #24.)

### Track Record: from advisory guess to family ruling

`predictions.py` deliberately leaves every prediction's `status` at `pending` — an LLM's
recollection is not a ruling on how Dad's bets turned out. Two modules layer verdicts on top of
it, and both write back into `predictions.json`.

`verdict_backfill.py` — **owner-gated and paid**; run via `make backfill-verdicts`. For each
prediction it gathers external evidence (a web search) and asks a T3 model to rule *with the
sources it relied on*, landing `evidence_*` fields (verdict, rationale, normalized source list)
so the family can see the receipts. Because it spends real money it preflights the conductor and
refuses to start when it's down. (Plan 0004 step 1, roadmap #11.)

`adjudicate.py` — the **human-override layer**; run via `make adjudicate` for a resumable
review loop over the unadjudicated predictions, writing `human_verdict` plus a free-text note.
Effective-verdict precedence is `human_verdict` > `evidence_verdict` > `llm_verdict` > `status`
> `pending`: an evidence-grounded ruling outranks an ungrounded one, and **a family ruling
always wins**. `--report` additionally emits the confidence **calibration** view — hit-rate
bucketed by his hedging language, plus "most right / most wrong" conviction boards (roadmap
#12). Its stdout *is* the product here (an interactive review loop), so this module keeps its
`print`s by design. Pure/offline.

### Family keepsakes

`reading_room.py` — the builder behind the dashboard's **Reading Room** tab (roadmap #21).
Joins `themes.json` (per-article theme label) and the manifest (ordering, word counts) to the
full bodies in `data/raw/*.json`, emitting `reading_room.json`: every column with its
paragraphs, reading time, theme tag, prev/next links and a "read on Forbes" deep link. Because
it embeds **full article text** it is **git-ignored** — regenerate on demand. A derived builder: `make
analyze` rebuilds it; `make reading-room` for custom ARGS. Deterministic and offline.

`year_in_review.py` — the annual counterpart to On This Day (roadmap #23); run via
`make year-in-review` (`ARGS="--year 2024"`; defaults to the last complete year). Reads
`themes.json`, `predictions.json` and the corpus and renders one keepsake email to
`data/cron/emails/` in the same Georgia-serif voice as the weekly note: how much he wrote, the
themes that dominated, and his most notable calls. **No conductor, network, or LLM** — safe
unattended. Delivery stays human-in-the-loop through the same Gmail-MCP draft path.

`delivery.py` — the reusable, side-effect-free half of keepsake delivery (plan 0003 /
decision **D9**): parses the git-ignored recipient list and assembles a dry-run summary that
**sends nothing**. `bin/create_gmail_draft.py` is built on it; `make send-on-this-day` and
`make send-year-in-review` are the owner's approval gates. Actual draft creation happens
through the Gmail MCP in a Claude session, never from here — so no mail credentials are ever
stored.

It is keyed on an **email kind** (`EMAIL_KINDS`, roadmap #48). Both keepsakes render into the
same `data/cron/emails/`, so each kind owns a filename pattern that matches only its own
files, the metadata log it reads the subject back from, and the fields the dry run reports. A
single `*.html` glob would let the annual digest be drafted as the weekly note — adding a kind
means adding a registry entry, never widening a pattern — and an unknown kind is refused by
name rather than falling back to the weekly note. `year_in_review.run()` derives its log path
from the email directory it was given rather than taking it as a separate argument, so a
caller that redirects the render cannot still append to the live cron log.

`weekly_column.py` — the **weekly column**'s compose/render core (roadmap #45, first slice;
design: the 2026-09-07 spec, Arc B). `build_evidence_pack(position, *, retrieve)` folds a
position's claims and retrieved passages into sources numbered `[1..n]`, **one per article**,
in date order. `compose(pack, *, generate)` writes the column in his voice with `[n]` markers
(the gate's errors can be passed back as `feedback` for a retry), and `render_html` produces the
Georgia-serif email. The closing **record is rendered from the position's tally, never
generated**, and `render_html` refuses an unresolved marker on its own.
`compose_verified(pack, *, generate, article_text)` loops compose → `citation_gate.verify`,
feeding the gate's errors back as `feedback`, and raises `UnverifiedColumn` when no draft passes
in `max_attempts` (default 3). The only runner, `weekly_column_run.py`, goes through
`compose_verified`, so an unverified column is never rendered or drafted. Selection
(`subject_selection.py`, #44) and the positions index (#43) are separate. Retrieval and generation are injected seams, as in
`rag_eval.py`, and the author is a parameter.

`subject_selection.py` — the weekly column's **subject selection** (roadmap #44).
`select(headlines, positions, *, embed, today) -> Candidate | None` scores every
(headline, subject) pair as **match × depth × adjudicated coverage × recency** (each in [0, 1]),
keeps each subject's best headline and returns the top one, or `None`, meaning **nothing this
week**, when it is under `MIN_SCORE` (0.20). That is a normal outcome. `Candidate.query` (the
headline) is the retrieval query for `weekly_column.build_evidence_pack`, and `breakdown()`
gives the four factors and their product. Match is the best cosine of the headline against the
subject's name or any single claim, **after centring on his mean claim**. On raw cosine the
deepest subjects were hubs that matched every headline (measured 2026-12-19; see the module
docstring and the `MIN_SCORE` comment for the calibration). Headlines come from
`on_this_day._fetch_headlines` or a file (`--headlines`). The embedder is an injected seam:
live it is `sbert-mpnet-v2` via the conductor, and `--offline` uses a lexical stand-in on an
uncalibrated scale. `make select-subject` prints the top 5 (`--json` for machines) and writes
nothing. With **no headlines at all** it exits 2 rather than printing "nothing this week":
`_fetch_headlines` swallows feed errors, and an outage must not read as a quiet week. `weekly_column_run.py` is its caller.

`weekly_column_run.py`: the weekly column's **runner** (roadmap #45). `run(headlines,
positions, *, embed, retrieve, generate, article_text, today)` chains `subject_selection.select`
→ `build_evidence_pack` (query = this week's headline) → `compose_verified` → `render_html`.
It returns an `Outcome` with one of the spec's outcomes, each deliberately different in
loudness. **`nothing`** (exit 0) writes no email. **`unverified`** (exit 3, so a crash's exit 1
stays distinguishable) writes only `failed_weekly_column_<date>.json` (errors, rejected draft,
pack) and renders nothing. **`verified`** (exit 0) writes `weekly_column_<date>.{html,json}`
into `data/cron/emails/`. No headlines at all is exit 2. Every outcome appends one
`weekly_column.jsonl` record. `weekly-column` is a `delivery.EMAIL_KINDS` kind with
`file_from_log`, so `latest_email_payload` takes the email named by the **newest record**, not
the newest file. That record must be `verified`, and its file must exist in the email
directory. A failed, quiet or feed-less week therefore withdraws last week's column, and a
backfill can't pair one week's subject with another week's body. `make send-weekly-column`
prints the D9 draft dry run. The compose seams are built lazily, so a quiet week never touches
the embeddings export or the conductor. Live seams
are the feeds, `sbert-mpnet-v2`, `semantic_search` and the conductor at T2 (local, never
paid). `make weekly-column ARGS=--dry-run` prints the prompt without composing, and `--offline`
needs no network or conductor. Not wired into the weekly job (`bin/`, owner).

`pack_relevance.py`: the weekly column's **on-subject test for retrieved passages** (roadmap
#45). Retrieval runs on the headline, and on 2026-12-20 it pulled oil and inflation pieces into
a China column. The citation gate can't see that, because every quote was genuine.
`subject_relevance(position, vectors, slugs)` returns `slug -> score`: the **centred** cosine of
an article to the mean vector of the position's own claim articles, all read from the sbert
article index on disk (`load_index`, which fails loud on a missing or misaligned index). It
never calls the conductor, so a substituted embedder cannot mix vector spaces here.
`build_evidence_pack(..., relevance=, min_relevance=)` keeps a passage-only source only at
`MIN_RELEVANCE` (0.10, calibrated 2026-12-26; see the constant's comment) or above. An
unscored one is dropped, and claim articles are always kept. The drops are listed in
`pack["relevance"]` and counted in the run record (`dropped_passages`), and they never reach
the prompt. The runner builds the scorer lazily (`_live_relevance`), so a quiet week never
loads the index.

`citation_gate.py` — the weekly column's **publish gate** (roadmap #46). Pure, stdlib only, and
it **fails closed**. `verify(column, pack, *, article_text) -> GateResult` (`ok`, `errors`,
`warnings`) checks four rules. The column is not empty. Every `[n]` is a source in the pack.
Every paragraph carries a marker (the title is exempt). Every quoted span of 4+ words appears
verbatim in an article its paragraph cites, with every fragment of an ellipsis quote in the same
article. Unbalanced quote marks, and an `article_text` seam that raises or returns nothing, are
errors. An uncited source is only a warning. `normalize_for_match` **drops** whitespace and every
kind of quote mark rather than collapsing them, because the corpus has glued words
(`caseagainstan`) and inner quotes. It also applies NFKC, case-folds and unifies dashes. Over the
raw corpus on 2026-12-18, 930/930 genuine 8-word spans passed and 930/930 one-word mutations
were caught.

### Evaluation harnesses & the Geo-LLM ladder

These establish whether Ask Dad is *trustworthy* and whether a fine-tune would beat it
(roadmap #25/#26, plans 0007/0008). All follow the same shape: the one networked seam is
**injected**, so the scoring math is pure and TDD'd offline, and the live CLI is owner-gated on
conductor reachability.

`rag_eval.py` — **RAG faithfulness** baseline; `make rag-eval`. Mirrors production exactly
(`semantic_search.search()` → answer only from retrieved snippets, cite by `title (year)`,
abstain with "I haven't written about that specifically"), then judges each answer for
citation accuracy, hallucination and correct abstention over the committed
`eval/questions.json`. Writes `data/analysis/rag_eval.json` — the bar any fine-tune must beat.

`voice_eval.py` — **voice fidelity**; `make voice-eval`. Blind A/B/C ranking: candidate
passages (`real` excerpt / `rag` answer / `finetuned` answer) are anonymized to labels with a
seeded, reproducible shuffle, ranked by a judge model on how much they read like Calhoun, then
un-blinded into win-rates, average ranks and a `finetuned_over_rag` head-to-head. Also computes
offline **style metrics** against his distinctive words (`--style-only` needs no judge).

`scoreboard.py` — **did this run beat the last one?**; `python -m analysis.scoreboard`. The
arithmetic behind plan 0011's console scoreboard, kept here beside the harnesses whose reports
it reads (`voice_eval.json`, `rag_eval.json`, and the `finetune_preflight` report's
`checks.length_budget.pct_over`, which `preflight_report()` runs because the preflight writes no
file) and the run series `voice_candidates.append_history` already
appends to `voice_eval_history.jsonl`. It computes nothing itself and writes nothing: every
reader is total, so a report the operator has never generated is an absence rather than a
traceback. Two judgements are the substance. **Direction is a property of the metric** —
`avg_rank` improves by falling, and `type_token_ratio` / `fingerprint_hits_per_1k` are *toward*
metrics with a target rather than a direction, because D15's finding was vocabulary over-use at
~2× the natural rate and scoring that "lower is better" would reward a model that had lost his
voice entirely. The target is the current report's own `real` source, measured fresh as the
corpus grows, falling back to D15's recorded numbers. **The previous run is the last earlier run
of the same experiment**, not the previous row group: the history interleaves conditions (D20
recorded a 2×2 in one day), so the adjacent group is usually a different condition with
differently-named arms that were never alternatives. D15 is carried as the standing `BASELINE`
so every run is read against the record it has to beat.

`voice_trials.py` — deterministic input builder for the above; `make voice-trials`. Turns 26a's
held-out split (`data/training/heldout.jsonl`) into a real `eval/voice_trials.json` skeleton —
each trial's prompt plus a length-balanced genuine excerpt, with `rag`/`finetuned` left as
paste-here placeholders. **Leakage-free by construction** (prompts come from the held-out
split). The output embeds real bodies, so it is git-ignored; the hand-authored
`eval/voice_trials.example.json` template is committed.

`training/retrain_watch.py` — **retrain LoRA when the corpus actually grows**;
`make retrain-check` (report-only, exit 1 = due) and `make retrain ARGS="--run"`.
D15/D19/D20 measured LoRA three times at ~453k tokens and it never beat the plain model, but
every run was **token-starved** — val loss bottoms at **0.74 epochs**, before the model reads
the corpus once. The open question is corpus *size*, so the thing worth automating is
"re-measure when there is meaningfully more text", not "search harder on the same text".
Decides on the **D3 fingerprint** (authority on *whether* the corpus changed) plus a token
delta (whether it changed *enough* — default 25k, ~5.5% of the corpus, so one ingested book
clears it and a routine weekly scrape does not). Executes prepare → preflight(`--strict`) →
train → optionally evaluate, stopping at the first failure; the preflight gate is not
forceable from here because a forced run produces numbers comparable to nothing. Evaluation is
opt-in (paid T3 judge). State lives in `data/training/retrain_state.json`; every completed run
records corpus size so the "how much text is enough" curve accumulates (#60). The subprocess
work sits behind one injected `step` seam, so no test starts a real training run.

`voice_candidates.py` — fills the skeleton above; `make voice-candidates`. The step that was
never automated, and the reason the Geo-LLM eval sat unrun for three months: somebody had to
hand-produce two passages per trial. An **arm** is one thing being compared — `finetuned`
(QLoRA adapter), `base-3b` (the *same* base with no adapter), `rag` (tier 2 + retrieval, the
shipped Ask Dad path) and `prompted-12b` (tier 2, style prompt, no retrieval). The last two are
the controls ADR **D17** lacked: without `base-3b` you cannot separate "the fine-tune lost" from
"a 3B model lost", and without `prompted-12b` you cannot tell how much of RAG's score is
retrieval rather than model size. It picks the **lowest-val-loss** checkpoint from the training
log — never the final adapter, which is the overfit one — and **refuses to write a trial set**
that still contains an empty or placeholder candidate. Generation defaults to 220 tokens with a
repetition penalty, for length parity with the reference excerpts. Following
`rag_eval`/`voice_eval`, everything networked or GPU-bound sits behind one injected
`generate(arm, prompts)` seam, so selection and assembly are unit-tested offline.

`geo_baseline.py` — freezes the pre-fine-tune numbers (plan 0008 step 26b). Reads the already
written `rag_eval.json` and curates it into `geo_llm_baseline.json` plus a short markdown note,
with a `voice` slot left pending for 26d. Makes **no** conductor calls of its own; if
`rag_eval.json` is absent it tells the owner to run `make rag-eval` and exits without writing.
Module CLI only (`python -m analysis.geo_baseline`).

`geo_llm_status.py` — assembles `data/analysis/geo_llm.json`, the snapshot behind the
dashboard's **Geo-LLM** tab: dataset stats, a sample training pair, the RAG/voice summaries,
the 26a–26f pipeline checklist, and any fine-tune registration marker. Called **directly by
`viz/build_dashboard.py`** during the dashboard build rather than from a `make` target, and
every field degrades to a safe default when its source file is missing — so the build never
breaks mid-experiment.

## 3. The conductor (LLM abstraction)

All model calls go to a **local OpenAI-compatible server** at `http://127.0.0.1:8080/v1`
(sibling repo `/Volumes/FamilyWorkDrive/development/local-llm-conductor` — not in this repo).
Code uses the `openai` Python SDK (or `fetch` from the browser) pointed at that base URL.

- **Chat:** `client.chat.completions.create(model="auto", messages=[...],
  extra_body={"tier": 2|3, "function": "text"})`. The conductor picks the actual model and
  injects `conductor.model_used` into the response.
- **Embeddings:** `client.embeddings.create(model="sbert-mpnet-v2", input=texts)`. The
  embedding model is **pinned** — vector spaces aren't comparable across models, so search,
  Ask Dad, and On This Day must all use the same one.
- **Tiers:** T1 `phi3:mini` (query expansion, ~free), T2 local reasoning model (free,
  default), T3 OpenRouter (paid; selected with `--remote` or the dashboard tier toggle).

No API keys in this repo; T3's `OPENROUTER_API_KEY` lives in the conductor's own `.env`.

**Preflight** (`analysis/conductor.py`, roadmap #6) — the single home for "is it up, and what
do I say if it isn't", replacing three byte-for-byte copies of `_conductor_up()`. `conductor_up()`
GETs `/models` (cheap — no model load) and treats any connection error or non-200 as down;
`require_conductor()` is what the owner-gated CLIs (`rag_eval`, `voice_eval`, `verdict_backfill`,
`embedding_compare`) call to abort with **exit 2** and one clear message before spending a paid
T3 request. The network call sits behind an injectable `opener`, so callers test the gating
offline. `make conductor-check` runs it standalone.

**Privacy guard** (`analysis/conductor.assert_remote_allowed`, roadmap #38, ADR D18) — the
preflight asks *can I call?*; this asks *am I allowed to send **this**?* T3 is the only tier
that leaves the machine, so `predictions._call` — the single chokepoint that sets
`allow_remote` — refuses a remote call carrying anything not provably `privacy: "public"`.
It **fails closed**: a caller that declares no `sources` is refused, `sources=[]` is the
explicit "no corpus material here", and an unreadable provenance block counts as private.
This matters because `ingest/` defaults new documents to `privacy: private` — his letters,
email and books are exactly what must never reach OpenRouter. Resolve slugs with
`analysis.utils.provenance_for_slugs()`, or `corpus_provenance()` when the prompt could quote
any article.

**Hub access** (`analysis/hub_offline.py`, roadmap #63) — the local `mlx` model loads in
`voice_candidates` and `retrain_watch` bypass the conductor and resolve weights through the
HuggingFace hub, which checks for a newer revision **even when the weights are cached** unless
`HF_HUB_OFFLINE` is set. An unattended run once stalled 35 minutes on a hung hub socket that
way. `hub_env(models)` goes offline only when every model is *provably* cached (`refs/main` →
a snapshot holding `config.json`, or a local directory) — a half-finished download stays online
so it can resume — leaves an explicit `HF_HUB_OFFLINE`/`TRANSFORMERS_OFFLINE` alone, and pins
the hub timeouts otherwise. `huggingface_hub` reads the flag **once, at import**, so in-process
callers run `apply_in_process` before importing `mlx_lm` (it also patches an already-imported
hub); `retrain_watch` passes the env to its `mlx_lm.lora` subprocess, keyed on the config's
`model:` line.

**Context-safe batches** (`analysis/llm_batching.py`, roadmap #64, plan 2026-12-01) — Ollama
does not reject an oversize prompt. A live probe on 2026-12-14 showed what actually happens.
`gemma4:12b-it-qat` served prompts up to ~3.4k real tokens. Longer ones ended up on the T2
fallback `gemma4:e4b`, which kept only ~2,048 tokens and dropped the oldest. In a prompt that
opens with its instructions, those were the instructions. The old 5-article psychoprofile map
batches (~12.5k estimated tokens) came back as prose summaries for 37 of 38 batches.
`estimate_tokens` is the repo's 4-chars-per-token heuristic, which runs ~15–20% high on this
corpus (the safe side). `pack(items, budget, size_of)` packs batches greedily, in order, under a
budget. `extract_json(text, kind)` reads fenced, preambled and (for arrays) cut-off replies,
and returns `None` instead of raising. Callers restate the task **after** the material, so
truncation would cut material rather than instructions.

**Psychoprofile map cache** (`psychoprofile.MapCache`, roadmap #68) — after #64 every article
is its own map batch (186 on 2026-12-23), so a weekly with one new article used to re-map all
of them. Now `data/analysis/psychoprofile_map_cache.jsonl` holds one parsed analysis per
article, append-only. It is gitignored, so a reset of the live checkout (as on 2026-12-11)
can't discard it. The key is sha256 of `MAP_CACHE_VERSION`, the tier, `MAP_HEADER` (which names
the subject), `MAP_TASK`, and the article's trimmed prompt block. Editing an article or the
prompt is therefore a miss; renaming a slug is not. Only uncached articles are batched. A
reply is cached only if it is *attributable*: one object per article, each with every key
the task asks for, and each naming its own article. The title may be the echoed
`Title (date)` or a cut-short form of it. Any other reply is still used for the run, but it
is mapped again next time. So are replies from `UNCACHED_MODELS` (the `gemma4:e4b` fallback,
which keeps only the tail of the prompt). Bump `MAP_CACHE_VERSION` to discard every entry.

> Full reference (exact signatures, return shapes, error/retry behavior, health check):
> [`conductor-contract.md`](conductor-contract.md).

## 4. Presentation

### Dashboard (`viz/build_dashboard.py` + `dashboard/template.html`)

`build_dashboard.py` is a **template injector**: it replaces `/*__*_DATA__*/` placeholders in
`template.html` with the analysis JSON (themes, psychoprofile, linguistics, manifest,
entities, embeddings, predictions) and writes `dashboard/index.html`. Missing inputs degrade
to empty stubs. The dashboard is **fully client-side** — vanilla JS + D3 v7 from CDN, no
build step, no backend. The only runtime calls are browser → conductor (for Ask Dad +
search embeddings). **Sixteen tabs:** Theme Map, Timeline, Psychoprofile, Linguistic DNA,
Influence Map, Raw Corpus, Semantic Search, **Ask Dad**, **Track Record**, Network,
Stance, Intellectual Arc, Calhoun-isms, Second Thoughts, Reading Room, Geo-LLM. The nav
`flex-wrap`s so added tabs can't overflow the row.

Tabs whose artifact is git-ignored for licensing (Reading Room, Calhoun-isms, Second Thoughts)
inline an **empty stub** on CI and fresh clones, and render a prompt naming the command that
builds them.

One placeholder is **transformed** rather than injected verbatim: `__MANIFEST_DATA__` runs
through `dedupe_manifest_payload()`, which applies the shared
`analysis.utils.dedupe_manifest_entries()` and re-derives `total_articles`. The manifest
legitimately records http/https URL twins of one article (23 in the current corpus, all
naming the same raw file); `load_articles()` collapses them for the analysis pipeline, and
the dashboard needs the same corpus view or it reports an inflated article count and draws a
duplicate Raw Corpus row per twin.

### Operator console (`dashboard/console.html`, served by `bin/serve_dashboard.py`)

A **second, separate** surface from the family dashboard: it feeds the corpus, turns the
flywheel crank, and keeps score (roadmap #42, plan 0011). It is server-bound by nature — it
writes files and starts jobs — so it is explicitly *not* covered by D4, which keeps
`index.html` client-side and self-contained. See **D21**.

`bin/serve_dashboard.py` gained `/console` (the page) and `/console/api/*` (JSON), both behind
the same Basic-Auth `_gate()` as everything else. Three structural rules, all tested in
`tests/test_console_gate.py` and `tests/test_console_funnel_gate.py`:

- **Off unless `DIGITAL_DAD_CONSOLE=1`.** Disabled means the routes 404 *and* the page is
  withheld from the static handler, so `console.html` cannot be fetched out of the published
  dashboard directory.
- **Refuses a Funnel-exposed port.** On startup it reads `tailscale serve status --json` and
  exits 1 if its own port is published to the internet. `make share` Funnels `:8443` →
  `127.0.0.1:8000`, so 8000 is off-limits; `make console` uses 8765.
- **Fails closed.** Tailscale present but unreadable ⇒ refuse. Tailscale absent ⇒ allow (no
  Funnel can exist). There is no override flag, by design.

The route table lives in one place (`CONSOLE_ROUTES`) and the gate test enumerates it, so a
route added by a later step of the plan cannot silently skip the auth assertions.

**The routes are thin callers, by design.** `ingest/upload.py` decides whether a
client-supplied file may become a path on disk, and `ingest/review.py` decides what accepting
an item means. The console is a second *front end* to both, never a second implementation — so
a decision made in the browser and the same decision made in `python -m ingest.review` cannot
drift apart:

| Route | Calls | Refusals |
|-------|-------|----------|
| `POST /console/api/upload?filename=` | `stage_upload` | 400 `UploadRejected`, 413 over the cap |
| `GET /console/api/queue` | `queue_view(load_all(…))` | — |
| `POST /console/api/review` | `apply_decision` | 404 `UnknownItem`, 400 any other `ReviewError` |
| `GET /console/api/scores?experiment=` | `scoreboard(…)`, fed `history_rows` and `preflight_report` | — (every reader is total) |

What the HTTP layer adds on top of those cores is only what HTTP makes possible:

- **The size cap is enforced twice, on purpose.** `stage_upload` caps `len(data)` — the payload
  is the fact and a `Content-Length` is only a claim — but that check can only speak once the
  bytes are in memory. The route therefore refuses an oversize *claim* first, before reading,
  so a declared 4 GB upload is a 413 rather than a memory-exhaustion on the Mac mini.
- **A body is JSON-capped too** (`MAX_JSON_BYTES`): a review decision is a handful of short
  strings, and anything larger is not one.
- **Client-supplied shapes are checked before they reach the cores.** `edit_item` calls
  `.items()` on `fields`, so a `"fields": "title"` would surface as an `AttributeError` — a 500
  and a traceback instead of a message the operator can act on.
- **Uploads are raw-body, not multipart.** The filename travels in the query string and the
  bytes are the body. A hand-rolled multipart parser (stdlib `cgi` is gone) in front of a
  write-to-disk endpoint would be new attack surface in the one place this plan says a bug is a
  real vulnerability.
- **The response carries the final filename, never the server path.** The inbox never
  overwrites, so a collision renames the file, and that rename is the thing the operator has to
  be told.

The ingest modules are imported **lazily**, inside the console handlers. The family dashboard
is read-only and has to keep serving even if the ingest tree cannot be imported; `bin/` is also
not a package, so the repo root reaches `sys.path` at that point rather than at module scope.
`CONSOLE_INBOX_DIR` / `CONSOLE_QUEUE_DIR` / `CONSOLE_MANIFEST_PATH` default to `None`, meaning
"whatever the ingest modules default to", which keeps the on-disk layout defined once in
`ingest/queue.py`; tests point them at a tmp dir. There is deliberately no
`CONSOLE_REJECTED_DIR` — the quarantine is derived from whichever queue is configured, so it
cannot be pointed somewhere the queue is not.

The page (`dashboard/console.html`) builds DOM nodes and assigns `textContent` throughout.
Titles, warnings and previews are text recovered from whatever file was dropped in the inbox,
so rendering any of it as markup would let an uploaded document run script in the operator's
browser — with the dashboard password already in the session.
`tests/test_console_page.py` asserts that in a live Chromium pass against the real server, and
also that only fields the operator *changed* travel with a decision: `edit_item` stamps every
date it accepts as `approximate`, so resending an untouched date would quietly demote one the
extractor was sure about.

**Uploading only fills `data/inbox/`.** Extracting those files into the review queue is the
job runner's `ingest` button — the same `make ingest` a terminal runs.

**The scoreboard panel renders verdicts, it never computes them.** `/console/api/scores` hands
the page `scoreboard()`'s payload as-is, and the page prints each metric's `verdict` verbatim.
It must not colour a number by the sign of its delta: for a *toward* metric a rise can be a
regression, and `tests/test_console_page.py` pins exactly that case. Its four inputs have the
same `None`-means-default seams as the ingest paths (`CONSOLE_VOICE_REPORT_PATH`,
`CONSOLE_RAG_REPORT_PATH`, `CONSOLE_HISTORY_PATH`, `CONSOLE_TRAINING_DIR`).

### Email (`analysis/on_this_day.py` + `bin/create_gmail_draft.py`)

On This Day and Year in Review each write an HTML email to disk; `create_gmail_draft.py
--kind <kind>` reads the latest one of that kind and emits it for Claude Code's **Gmail MCP**
to turn into a draft (no SMTP, no auto-send today).

## 5. Training (`training/prepare.py`)

Builds fine-tune inputs from the corpus: `finetune.jsonl` (raw text), `instruct.jsonl`
(quality-filtered chat format), `corpus.txt`, `metadata.csv`. Quality filter: word_count ≥
400 and TTR ≥ 0.3. `notebooks/finetune_qlora.ipynb` is the (WIP) QLoRA fine-tune.

`training/dapt.py` (`make dapt-prep`, roadmap #54) derives the continued-pretraining set from
that output: his prose as plain `{"text"}` records, on exactly the instruction split's articles
(read from `metadata.csv`, split by `prepare`'s own functions), staged into
`data/finetune_run/dapt/` behind a five-check preflight. See `training/README.md` § DAPT.

## 6. Data layout

```
data/
  manifest.json              # master article index
  raw/{slug}.json            # one per article (gitignored — licensing)
  analysis/
    linguistics.json themes.json entities.json psychoprofile.json(.md) predictions.json
    embeddings.npy embeddings_meta.json embeddings.json   # (gitignored)
    runs.jsonl               # per-module run log + fingerprints + LLM cost
  training/                  # finetune.jsonl instruct.jsonl corpus.txt metadata.csv (gitignored)
  cron/
    weekly.log weekly_summary.jsonl launchd.{out,err}
    emails/on_this_day_*.html  on_this_day.jsonl
    emails/year_in_review_*.html  year_in_review.jsonl
```

## 7. Automation & scheduling (macOS launchd)

- **Weekly** — `bin/com.calhoun.digitaldad-weekly.plist` → `bin/weekly_run.sh`, Sundays
  03:00. Conductor health check (clears stale WAL, restarts daemon), then `make scrape /
  analyze / dashboard / on-this-day`. Records worst exit code; never aborts the chain.
- **Agents (fleet v2)** — `com.calhoun.agent-digital-dad-builder` (01:00) runs
  `scripts/daily_routine_prompt.md`; a reviewer merges via fleet-merge; a monthly roadmap job
  plans. Installed by the fleet repo's `install_fleet.sh`. The v1
  `com.calhoun.digitaldad-daily` plist and trampoline are retired.

Because the repo lives on an **external volume**, the daily agent uses a trampoline staged
on the system disk and requires a one-time **Full Disk Access** grant for `/bin/bash`.
