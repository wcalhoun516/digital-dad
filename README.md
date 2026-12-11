# Digital Dad

[![verify](https://github.com/wcalhoun516/digital-dad/actions/workflows/verify.yml/badge.svg)](https://github.com/wcalhoun516/digital-dad/actions/workflows/verify.yml)

**Preserving a father's intellectual legacy.**

Dr. George Calhoun has spent years writing for Forbes — hundreds of articles on
telecommunications, technology policy, ESG, nuclear energy, and the forces that
shape our economic future. This project captures that body of work, analyzes it
with natural language processing and large language models, and presents it as an
interactive, explorable archive.

It is, at its core, a son's attempt to understand his father's mind through the
words he chose to share with the world.

---

## What This Does

1. **Scrapes** every Forbes article by Dr. George Calhoun into structured JSON
2. **Analyzes** the corpus: thematic clustering, linguistic fingerprinting, and
   an LLM-generated psychoanalytic author profile
3. **Lets you talk to the archive** — Ask Dad is a RAG chat where you ask a
   question and get an answer in his voice, grounded in the articles he wrote
4. **Tracks his predictions** — every falsifiable claim is extracted, dated, and
   audited against what actually happened
5. **Keeps the family connected** — a weekly email surfaces whichever article
   from the archive is most relevant to this week's news
6. **Visualizes** it all in a self-contained nine-tab interactive dashboard
7. **Prepares** the corpus for LLM fine-tuning

## Quick Start

```bash
# Clone and install
git clone https://github.com/wcalhoun516/digital-dad.git
cd digital-dad
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[all]"
playwright install chromium

# All LLM calls (psychoprofile, embeddings, Ask Dad, predictions)
# route through the local-llm-conductor service on port 8080:
#   curl http://127.0.0.1:8080/health
# No API keys are needed in this repo. T3 (--remote) needs OPENROUTER_API_KEY
# set in the conductor's own .env, not here.

# Run everything (uses T2 local LLM by default, free)
make all

# Or run each step independently
make scrape                              # Scrape Forbes articles
make analyze                             # Run NLP + LLM analysis (T2 local)
make analyze ARGS="psychoprofile --remote"  # Use T3 remote (costs money)
make analyze ARGS="predictions"          # Extract falsifiable predictions + LLM verdicts
make dashboard                           # Build the interactive dashboard
make search QUERY="nuclear policy"       # Semantic search across the corpus
make on-this-day                         # Generate weekly "On This Day" email

# View the dashboard
make serve       # Opens http://localhost:8000
```

### Developing

```bash
pip install -e ".[dev]"   # pytest, ruff, pre-commit
make verify               # ruff check + pytest + dashboard smoke build (what CI runs)

# Optional git hooks (roadmap #5) — run the same checks on `git commit`:
make hooks                # installs .pre-commit-config.yaml (one-time per clone)
make lint-json            # standalone: validate the committed data/analysis/*.json parse

# Run all hooks on demand without committing:
pre-commit run --all-files
```

Two hooks fire on commit: **ruff check** on staged Python (matching `make verify`) and a
**JSON-validity** check on staged `data/analysis/*.json` so a malformed analysis artifact
can't be committed. Both are `repo: local` — they reuse the tools in `.venv`, so no network
fetch is needed. Formatting stays on-demand via `make fmt` (not a blocking hook).

`make lint` covers every package we ship — `analysis scraper viz training tools bin tests`
(`LINT_PATHS`). The one carve-out is **E501 (long lines) in the source packages**: most of
those lines are embedded LLM prompt literals, and re-wrapping one edits the prompt the model
actually sees, so that cleanup is its own reviewed pass. `tests/` stays fully gated, and
`tests/test_lint_scope.py` fails if a package ever drops out of the gate.

## Project Structure

```
scraper/        Web scraper with Playwright + BeautifulSoup + Wayback fallback
analysis/       NLP pipeline: themes, linguistics, psychoprofile, predictions, RAG, email
  predictions.py   Track Record — falsifiable prediction extraction + LLM verdicts
  on_this_day.py   Weekly email — matches news headlines to the archive
  semantic_search.py  Embeddings + RAG snippets for Ask Dad chat
viz/            Dashboard build script (injects data into HTML template)
dashboard/      Interactive visualization (D3.js, vanilla JS, no build step)
data/
  raw/          Individual article JSON files (gitignored)
  analysis/     Analysis outputs (themes, linguistics, psychoprofile, predictions)
  cron/emails/  Rendered keepsake emails: "On This Day" (weekly) + "Year in Review" (annual)
  training/     Fine-tuning data: JSONL, plain text corpus, metadata CSV
bin/            Scripts: weekly cron, conductor restart, Gmail draft helper
```

## The Scraper

The scraper uses a three-tier strategy to handle Forbes's anti-bot protections:

1. **Playwright + stealth** for discovering article URLs via infinite scroll
2. **Requests + BeautifulSoup** for extracting individual article content
3. **Wayback Machine CDX API** as a reliable fallback

Articles are saved as JSON with title, date, body text, tags, and word count.

## The Analysis

- **Theme clustering** via TF-IDF + KMeans — groups articles by intellectual
  territory and tracks how topics evolve over time
- **Linguistic fingerprint** — sentence length distributions, vocabulary richness,
  readability scores, and the words that make his writing distinctively *his*
- **Psychoanalytic author profile** — a conductor-routed LLM (local Ollama by
  default, optionally a T3 remote model) analyzes the full corpus to surface
  dominant intellectual concerns, rhetorical patterns, emotional register, core
  values, and recurring fixations
- **Semantic search index** — every article is embedded via the conductor's
  `/v1/embeddings` endpoint (pinned to `sbert-mpnet-v2` for index consistency)
  and stored as a NumPy matrix for instant cosine similarity search
- **Track Record** — extracts every falsifiable prediction from the corpus via
  LLM, then runs an advisory verdict pass (vindicated / wrong / mixed / pending).
  The extraction is resumable: if the conductor crashes mid-run, rerunning picks
  up from where it left off (progress is checkpointed every 10 articles). Failed
  articles are skipped with a warning rather than aborting the whole run.
  The family can override any verdict by editing `data/analysis/predictions.json`
- **"On This Day" email** — matches this week's news headlines against the corpus
  by cosine similarity, generates a 2-3 sentence intro in Dr. Calhoun's voice,
  and saves the email for delivery via Gmail draft

## Intellectual Arc — theme evolution over time

A deterministic post-processing pass over the theme clustering that traces *how Dad's
focus shifted year over year*. It reads `data/analysis/themes.json` (no LLM, no network)
and derives, for each calendar year, the dominant theme and its share; the
year-over-year rises, fades, emergent, and vanished themes; an overall most-grown /
most-declined summary; and a plain-prose narrative assembled from those numbers (so the
copy can never drift from the data).

```bash
make analyze ARGS="themes"     # build the theme clusters first (if not already)
make intellectual-arc          # write data/analysis/intellectual_arc.json
make intellectual-arc ARGS="--dry-run"   # print the narrative, write nothing
```

Output `data/analysis/intellectual_arc.json` has `overall`, `by_year`, `shifts`, and a
`narrative` string. A future slice can richen the narrative through the conductor and
surface the arc as a dashboard panel.

## Reading Room — sit and read the archive

The dashboard's **Reading Room** tab is a clean, paginated full-article reader: every
column in full, newest-first, with its theme, an estimated reading time, prev/next
navigation, and a link back to the original on Forbes. It's the "read" companion to Ask
Dad's "query" — for when the family just wants to *read* Dad's writing.

The reader's data is built by a deterministic, offline pass that joins the metadata in
`data/analysis/themes.json` with the full article bodies in `data/raw/*.json` (no LLM, no
network — safe to run unattended):

```bash
make reading-room                        # write data/analysis/reading_room.json
make reading-room ARGS="--dry-run"       # report counts, write nothing
make reading-room ARGS="--limit 20"      # only the newest 20 articles
make dashboard                           # surface it in the Reading Room tab
```

Because `reading_room.json` embeds full article text, it is **git-ignored** (like
`embeddings.json`) and regenerated on demand — it lives only in your local build and the
git-ignored `dashboard/index.html`, never in the repo or CI. When it's absent (a fresh
clone), the dashboard inlines an empty stub and the tab shows a "run `make reading-room`"
prompt instead of article text.

## Ask Dad — RAG Chat

The centerpiece interactive feature. Ask a question about any topic Dad has
written about and get an answer *in his voice*, grounded in his actual articles.

**How it works:**

1. Your question is expanded into focused search terms via phi3:mini (hybrid
   retrieval — both the raw query and the expanded version are embedded).
   The conductor then auto-swaps: unloads phi3:mini to free GPU memory.
2. Both versions are embedded via sbert-mpnet-v2 (in-process) and compared
   against the full corpus index via cosine similarity, merged by max score
   per article, and the top 8 are retrieved
3. A rich system prompt is built from the psychoprofile (intellectual dimensions,
   personality traits, rhetorical patterns) and the linguistic fingerprint
   (sentence length, em-dash frequency, vocabulary richness)
4. The conductor swaps again: unloads sbert, loads qwen2.5:14b (T2) or routes
   to Claude Sonnet (T3). The LLM streams a response with the retrieved article
   snippets as context, writing as Dr. Calhoun would — complete with his
   characteristic turns of phrase, his tendency to frame arguments historically,
   and his fondness for the well-placed em dash
5. Each answer footnotes its source articles with titles and dates

**Tier toggle:** The dashboard offers T2 (local, free, qwen2.5:14b) or T3
(Claude Sonnet via OpenRouter, ~$0.01–0.03/query). T3 produces noticeably
better persona adherence. The actual cost from the OpenRouter response is
displayed after each query.

```bash
# Requires conductor running on port 8080
# Open dashboard → Ask Dad tab, or use the conductor API directly
curl http://127.0.0.1:8080/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"What does Dad think about nuclear energy?"}],
       "stream":true, "tier":2, "function":"text"}'
```

**Is it trustworthy? (RAG faithfulness eval)** — `analysis/rag_eval.py` measures whether
Ask Dad answers from real passages, cites them correctly, and abstains instead of
inventing. It runs the production retrieval (`semantic_search.search`) + a grounded
generation over a held-out question set (`eval/questions.json` — questions answerable from
the corpus plus deliberately-unanswerable ones), then an LLM judge (T3) scores how many
claims are grounded. Headline metrics: **grounding / hallucination rate**, **abstention
accuracy** on unanswerable questions, **false-abstention rate** (over-refusal on answerable
ones), and **citation coverage**. This is the baseline any future voice fine-tune (#26)
must beat.

**Is the conductor up? (preflight)** — every owner-gated eval below shares one health check,
`analysis/conductor.py` (`require_conductor()`): a cheap `GET /models` against the conductor,
plus one clear "it's down, here's what to do" message. The evals call it before spending a
paid T3 request; you can also run it standalone as a gate in scripts or `make`:

```bash
make conductor-check                 # exit 0 if the conductor is up, 2 if it's down
make conductor-check ARGS="--base-url http://host:8080/v1 --timeout 2"
```

```bash
# Owner-gated: the judge pass makes paid T3 calls, so it refuses to run if the conductor
# is down. Writes data/analysis/rag_eval.json. Run deliberately, not from automation.
make rag-eval                       # full question set
make rag-eval ARGS="--limit 5"      # quick smoke
make rag-eval ARGS="--judge-tier 2" # free local judge (lower-quality scores)
```

**Does the fine-tune sound like him? (voice-fidelity eval)** — `analysis/voice_eval.py`
(plan 0008 step 26d) is a **blind A/B/C** harness for the "Geo LLM" experiment: for each
held-out prompt it gathers candidate passages from different sources — a `real` Calhoun
excerpt, the `rag` (Ask Dad) answer, and the `finetuned` model's answer — anonymizes them
to labels A/B/C so the judge can't tell which is which, asks a T3 judge to rank them by how
much they read like his voice, then un-blinds and aggregates **win-rate**, **average rank**,
and **head-to-head** (e.g. `finetuned_over_rag`) per source. Blinding is seeded, so a run is
reproducible and auditable. Trials live in `eval/voice_trials.json` (shape:
`eval/voice_trials.example.json`); the real trials are owner-produced once 26c's adapter
exists, since the `finetuned` candidate needs the trained model.

**Seed the trials from the held-out split** — `analysis/voice_trials.py` (`make voice-trials`)
builds the `eval/voice_trials.json` skeleton deterministically from 26a's
`data/training/heldout.jsonl`: it fills each held-out `prompt` and a length-balanced `real`
excerpt, leaving `rag`/`finetuned` as placeholders for you to paste. Because the prompts come
from the held-out split (which excludes the #25 RAG-eval articles), the trials are
leakage-free by construction. It is pure/offline (no conductor, no paid calls — safe to run
unattended), and the generated file embeds real article bodies so it's gitignored.

```bash
make voice-trials                     # seed every held-out prompt
make voice-trials ARGS="--limit 10"   # cap how many trials the judge will see
make voice-trials ARGS="--seed 42"    # reproducible representative sample

# Then fill the rag/finetuned passages and run the (owner-gated) judge.
# The judge pass makes paid T3 calls, so it refuses to run if the conductor is down.
# Writes data/analysis/voice_eval.json. Run deliberately, not from automation.
make voice-eval                       # rank all trials
make voice-eval ARGS="--judge-tier 2" # free local judge (lower-quality scores)
```

Alongside the judge's ranking there is a **deterministic style companion**: each candidate
passage is scored with `training.finetune_config.style_metrics` (type-token ratio, average
sentence length, and a Calhoun-"fingerprint" hit rate against the distinctive words in
`data/analysis/linguistics.json`), then aggregated per source with a **delta vs `real`**. It
is judge-independent — no conductor, no paid calls — so it gives a deterministic voice signal
even before any fine-tune is trained, and the full judged report folds it in too.

```bash
# Offline + free; safe to run unattended. Writes data/analysis/voice_style.json.
make voice-style
```

## The Calhoun Track Record — Prediction Tracker

Extracts every falsifiable prediction Dr. Calhoun made across his entire corpus,
dates them, categorizes them by topic and confidence level, and runs an LLM
verdict pass to assess whether each one was vindicated, wrong, mixed, or still
pending.

**How it works:**

1. Each article is sent through the conductor (T3 recommended for quality) with
   a prompt that extracts predictions, the date they were made, the target
   horizon, and Dr. Calhoun's confidence language ("hedged" / "confident" /
   "certain")
2. A second LLM pass audits each prediction against real-world outcomes, using
   the model's knowledge of what actually happened after the prediction date
3. LLM verdicts are clearly labeled as advisory (`verdict_source: "llm"`) —
   the family can override any verdict by editing `predictions.json` directly
   and changing `verdict_source` to `"manual"`

**Resilience:** The extraction is resumable — progress is checkpointed every 10
articles, failed articles are skipped rather than aborting, and API calls retry
up to 3 times with backoff. A crashed conductor won't lose work; just restart
and rerun.

```bash
# Extract predictions (T2 local, free but slower/lower quality)
make analyze ARGS="predictions"

# Extract via T3 (Claude Sonnet, better quality, costs money)
make analyze ARGS="predictions --remote"

# Dashboard → Track Record tab for interactive browsing
# Filter by topic, verdict, confidence level
```

**Dashboard tab:** Filterable cards showing each prediction with its date,
source article, topic, confidence language, and LLM verdict with reasoning.
Aggregate stats show the breakdown by verdict, topic, and year.

**Evidence-grounded verdicts (optional, owner-run):** Beyond the from-memory LLM
verdict, an evidence-augmented pass can ground each ruling in external sources and
record the receipts. It makes paid T3 calls and refuses to run if the conductor is
down, so it's an explicit owner command — never automation:

```bash
# Backfill grounded verdicts for a handful of predictions (resumable, saves every 10)
make backfill-verdicts ARGS="--limit 20"

# Or ground them against evidence you curate by hand (fully offline, deterministic)
make backfill-verdicts ARGS="--evidence-file evidence.json"
```

It writes `evidence_verdict` / `evidence_verdict_reasoning` / `evidence_sources`
fields. Verdict precedence is **human > evidence > llm > status**: the grounded
verdict outranks the from-memory one, but a family `make adjudicate` ruling always
wins. The dashboard marks grounded cards with an "evidence-grounded" badge and links
the sources. Wiring a live web-search evidence provider is the owner's integration
step (confirm the conductor's search contract first); the default pass supplies no
evidence and lets the model rule from its own knowledge.

## "On This Day" Weekly Email

Every Sunday, the weekly cron picks the most thematically relevant article from
the archive given the week's news, writes a 2–3 sentence intro in Dr. Calhoun's
voice, and saves it as an HTML email.

**How it works:**

1. Fetches headlines from Reuters (business, tech) and NYT (business) via RSS
2. Embeds each headline via the conductor's sbert-mpnet-v2 endpoint
3. Finds the corpus article with the highest cosine similarity to any headline
4. Generates a 2–3 sentence intro via the conductor T2 LLM, written as
   Dr. Calhoun introducing his own article in the context of this week's news
5. Saves the email HTML to `data/cron/emails/on_this_day_YYYY-MM-DD.html`
6. Logs results to `data/cron/on_this_day.jsonl`

```bash
# Generate manually
make on-this-day

# Approval gate — show who/what the latest email would go to (sends nothing)
make send-on-this-day

# Create a Gmail draft (via Claude Code with Gmail MCP)
python bin/create_gmail_draft.py
```

**Delivery is approval-gated** (Decision D9): the email is never sent automatically
and no mail credentials are stored. Recipients live in `data/cron/recipients.txt`
(gitignored; one address per line, `#` comments ignored — copy
`data/cron/recipients.example.txt` to start). The owner runs `make send-on-this-day`
to review the recipient list and matched article, then has Claude Code create the
Gmail draft via the Gmail MCP and sends it from Gmail — a human stays in the loop.

The email turns the static archive into a living thing — once a week, the family
gets a small artifact: dad explaining the present through something he wrote in
the past.

## "Year in Review" Annual Digest

Once a year, look back over everything Dr. Calhoun published in a single calendar
year and assemble a keepsake email: how much he wrote, the themes that dominated,
and a handful of his most notable predictions — in the same Georgia-serif voice as
the weekly note.

Unlike "On This Day," this is **deterministic and offline**: it reads the analysis
outputs already on disk (`data/analysis/themes.json` for the year's articles + theme
labels, `data/analysis/predictions.json` for the notable calls) and makes **no
conductor, network, or LLM calls** — so it is safe to run unattended.

```bash
# Build the digest for the latest complete calendar year → data/cron/emails/
make year-in-review

# A specific year, or a preview that writes nothing
make year-in-review ARGS="--year 2024"
make year-in-review ARGS="--dry-run"

# Approval gate — show who the latest digest would go to (sends nothing)
make send-year-in-review
```

The email is saved to `data/cron/emails/year_in_review_YYYY.html`, and the render
appends a record to `data/cron/year_in_review.jsonl` so its subject survives to
delivery time. Delivery stays human-in-the-loop via the same Gmail-MCP draft path as
On This Day (Decision D9) — nothing is sent automatically.

### One delivery path, several kinds

Both keepsake emails render into `data/cron/emails/` and share one approval gate.
`analysis/delivery.py` keys it on an **email kind** (`EMAIL_KINDS`), each carrying its
own filename pattern, metadata log, and the fields the dry run reports:

| Kind | Renders | Log | Approval gate |
|------|---------|-----|---------------|
| `on-this-day` | `on_this_day_*.html` | `on_this_day.jsonl` | `make send-on-this-day` |
| `year-in-review` | `year_in_review_*.html` | `year_in_review.jsonl` | `make send-year-in-review` |

Each pattern matches **only its own** files. A single `*.html` glob would let the
annual digest be drafted as the weekly note, so widening it is not the way to add a
kind — add an `EMAIL_KINDS` entry instead. An unrecognized kind is refused by name
rather than quietly falling back to the weekly note.

The printable anthology is deliberately **not** a kind: it is a print artifact in
`data/analysis/`, and mailing it means attaching a PDF, which the Gmail-MCP payload
(an HTML body) does not carry. That is a separate decision, not an oversight.

## "Best Of" Printable Anthology

A printable keepsake of his strongest writing across the whole archive: the
predictions the record vindicated, ranked by how boldly he made them, plus a
signature piece for each dominant theme. Rendered as a clean, print-optimized HTML
document the family can open in a browser and **"Print → Save as PDF."**

Like Year in Review, this is **deterministic and offline**: it reads the analysis
outputs already on disk (`data/analysis/predictions.json` for his vindicated calls,
`data/analysis/themes.json` for the theme clusters + articles) and makes **no
conductor, network, or LLM calls** — so it is safe to run unattended.

```bash
# Build the anthology → data/analysis/anthology.html (+ anthology.json)
make anthology

# Tune how much to include, or preview without writing anything
make anthology ARGS="--calls-limit 12 --themes 8"
make anthology ARGS="--dry-run"
```

Two files are written to `data/analysis/` (both git-ignored — regenerate on demand):
`anthology.html` (the print-ready keepsake) and `anthology.json` (the excerpt-level
selection behind it). Binary PDF generation is deliberately deferred to a later slice
— browser "Save as PDF" is the interim path, which avoids a headless-browser/weasyprint
dependency.

## The Dashboard

A self-contained HTML file (`dashboard/index.html`) with nine tabs:

| Tab | Description | Requires Conductor? |
|---|---|---|
| Theme Map | D3 force-directed bubble chart of articles by topic | No |
| Timeline | Scrollable arc of an intellectual career | No |
| Psychoprofile | Narrative report with radar chart | No |
| Linguistic DNA | Histograms, bar charts, and trends | No |
| Influence Map | Named entities extracted from the corpus | No |
| Raw Corpus | Searchable table of every article | No |
| Search | Semantic search via inlined embeddings + live query embedding | Yes |
| Ask Dad | RAG chat in Dr. Calhoun's voice (see above) | Yes |
| Track Record | Filterable prediction cards with LLM verdicts (see above) | No |

Open directly in a browser — no server or build step required for the static
tabs. Run `make serve` for `http://localhost:8000`.

The dashboard is built by `viz/build_dashboard.py`, which reads JSON analysis
outputs and injects them into `dashboard/template.html` at `/*__PLACEHOLDER__*/`
markers. Rebuild after any analysis change with `make dashboard`.

**Memory management:** The conductor automatically swaps Ollama models on the
16GB Mac mini — it tracks which model is loaded and preemptively unloads it
before loading a different one (e.g. phi3:mini for query expansion → unload →
sbert for embeddings → unload → qwen2.5:14b for the response). Consecutive
calls to the same model stay hot with no reload penalty. Heavy batch jobs
(like full prediction extraction) should still be run separately from Ask Dad
to avoid concurrent memory pressure.

## The Operator Console

A second, separate web surface for *running* the project: drop files in, review what was
extracted from them, and accept them into the corpus — without a terminal. The family
dashboard above is read-only and opens anywhere; the console writes files and is
server-bound. They are deliberately two surfaces (see **D21** in
[`docs/decisions.md`](docs/decisions.md)).

```bash
# Starts the same server with the console switched on, on a tailnet-only port.
DIGITAL_DAD_DASHBOARD_PASSWORD=... make console     # → http://127.0.0.1:8765/console
```

**It is off unless you ask for it.** `DIGITAL_DAD_CONSOLE=1` is the only thing that enables
it; anything else leaves every route below returning 404, and `/console.html` is withheld
from the static file handler too, so the page cannot be reached by asking for the file
directly. The withhold compares *which file* the request resolves to, not how the URL was
spelled, so `/console%2Ehtml` and `/CONSOLE.HTML` are refused along with it.

**It will not run without a password.** `DIGITAL_DAD_ALLOW_OPEN=1` serves the read-only
dashboard with no password for trusted local use; the console does not get that bargain and
refuses to start without `DIGITAL_DAD_DASHBOARD_PASSWORD`.

**It refuses to start on a public port.** `make share` publishes the dashboard to the
internet through Tailscale Funnel. The console must not ride along: at startup it reads
`tailscale serve status --json`, and if its own listen port is Funnel-exposed it prints
`REFUSING TO START` and exits 1. If Tailscale is installed but its state cannot be read, it
also refuses — an unanswered "is this port public?" is not a yes. `CONSOLE_PORT` (default
8765) keeps it off the dashboard's 8000.

| Route | Method | What it does |
|---|---|---|
| `/console` | GET | The console page (`dashboard/console.html`) |
| `/console/api/health` | GET | Confirms the console is enabled; lists the live route table |
| `/console/api/upload` | POST | Writes one file into `data/inbox/`; `?filename=` names it, the raw body is the bytes |
| `/console/api/queue` | GET | The pending review queue, per source rather than per document |
| `/console/api/review` | POST | Applies one accept / edit / reject decision |
| `/console/api/job` | POST | Starts one named job from the closed registry |
| `/console/api/job` | GET | The current job's state — name, status, pid, exit code |
| `/console/api/job/log` | GET | Tails that job's output; `?offset=` is a byte count to resume from |
| `/console/api/scores` | GET | The scoreboard: the latest eval run against the previous one and D15; `?experiment=` narrows it |

Uploads are validated before anything touches disk: the name must be a bare filename (no
path separators, no leading dot, no control characters), the extension must belong to a
registered ingest handler (`.eml`, `.epub`, `.mbox`, `.md`, `.pdf`, `.txt`), and the file must be
under 25 MB. A name that looks like a path is **rejected, never repaired**. Nothing uploaded
is ever executed.

Every route is behind the same Basic Auth gate as the dashboard, and
`tests/test_console_gate.py` enumerates the route table to prove it — a route added later
cannot skip the gate. Upload and review are thin callers of `ingest/upload.py` and
`ingest/review.py`, the same modules `make ingest` and `make ingest-review` use, so the
console and the CLI reach the same decision.

**Jobs run as subprocesses, never in the request handler.** A `make ingest` takes minutes and
a training run takes hours, so `/console/api/job` spawns the child and returns immediately;
a watcher thread records how it ended. The registry is closed — an operator picks a *name*,
never a command, and the commands are argv lists rather than shell strings:

```
ingest · finetune-prep · finetune-preflight · voice-style     (cheap)
train · voice-eval                                            (costly — GPU hours or paid calls)
```

**One at a time, refused rather than queued.** A second start returns **409**, because two
trainers on one GPU is a corrupt result rather than a slow one, and an operator who isn't
told their click did nothing will click again. An unknown job name is a 400.

**Liveness is re-derived, never trusted.** The state file outlives the process, so a record
still claiming `running` with nothing behind it would refuse every future job forever; each
read checks the pid and rewrites a dead `running` as `interrupted`.

**The scoreboard is the dial on the flywheel.** It reads what the pipeline already wrote —
`voice_eval.json`, `rag_eval.json`, the append-only `voice_eval_history.jsonl`, and a live
preflight over the training split — through `analysis/scoreboard.py`, the same core
`python -m analysis.scoreboard` prints. Each run is compared with the last earlier run *of the
same experiment*, never simply the row above it, and with **D15's standing baseline** (the
fine-tune placed last in every trial: 0% win-rate, average rank 2.88). Style metrics such as
type-token ratio are scored by distance to his real prose, not by which way they moved. On a
machine with one run per experiment, every run-over-run verdict reads `unknown`, because there
is nothing yet to beat.

## Conductor Dependency

All LLM and embedding calls route through the
[local-llm-conductor](../local-llm-conductor/) running at
`http://127.0.0.1:8080`. If the conductor is down, Ask Dad, Search, prediction
extraction, and On This Day will fail.

```bash
# Check if conductor is running
curl http://127.0.0.1:8080/health

# Restart it (kills stale processes, clears lock files, verifies health)
bash bin/conductor-restart.sh

# Or via launchd
sudo launchctl bootout system/com.calhoun.conductor
sudo launchctl bootstrap system /Library/LaunchDaemons/com.calhoun.conductor.plist
```

The conductor uses SQLite in DELETE journal mode (not WAL) for reliability on the
external drive, and automatically swaps Ollama models to stay within the 16GB
memory budget. The weekly cron (`bin/weekly_run.sh`) checks conductor health
before running analysis steps and restarts it if needed.

## Note on Data

Raw article files are gitignored to respect Forbes's content. Run `make scrape`
to populate them locally. Analysis outputs are tracked in the repo.

## Weekly auto-update

A launchd agent runs every Sunday at 03:00 to scrape any new articles, refresh
the analyses (modules with unchanged corpus fingerprints are skipped), rebuild
the embedding index, regenerate the dashboard, and generate the weekly "On This
Day" email.

```bash
# Install (idempotent — safe to re-run)
bin/install_weekly_cron.sh

# Run manually any time
bin/weekly_run.sh

# Check next scheduled run / state
launchctl print "gui/$(id -u)/com.calhoun.digitaldad-weekly" | grep -E "next|state"

# Uninstall
launchctl bootout "gui/$(id -u)/com.calhoun.digitaldad-weekly"
```

Logs land in `data/cron/weekly.log` and a structured one-line-per-run summary
goes to `data/cron/weekly_summary.jsonl`. macOS launchd reschedules missed runs
on the next wake, so the Mac mini being asleep at 3am is fine.

---

## Daily product-dev agent

Separate from the weekly *data* refresh above, a second launchd job improves the
*product* itself. Every day at **01:00** it runs Claude headlessly against a
strict playbook ([`scripts/daily_routine_prompt.md`](scripts/daily_routine_prompt.md))
and opens **one small, reviewable draft PR** on a `daily/*` branch. It never
merges and never pushes to `main` — you review during the day and merge what you
like. It picks work in priority order: pre-baked plans in
[`docs/plans/ready/`](docs/plans/ready/) → pins in
[`docs/daily-log.md`](docs/daily-log.md) → the [roadmap](docs/roadmap.md).

```bash
# Install (idempotent). Repo is on an external volume, so this also prints the
# one-time Full Disk Access grant you must give /bin/bash.
scripts/launchd/install_launchd.sh

# Safe verification — runs all preflight but opens NO PR
DAILY_ROUTINE_DRY_RUN=1 bash "$HOME/digital-dad-launchers/daily_routine.sh"

# Check next scheduled run / fire a real run now (opens a draft PR) / uninstall
launchctl print     "gui/$(id -u)/com.calhoun.digitaldad-daily" | grep -E "next|state"
launchctl kickstart -k "gui/$(id -u)/com.calhoun.digitaldad-daily"
scripts/launchd/uninstall_launchd.sh
```

**How it chooses work**, each run, in strict order:

1. **Resume** any in-progress `daily/*` PR newer than 3 days (so a PR can deepen over a
   couple of days before you review it).
2. **Pre-baked plans** — the oldest `NNNN-*.md` in [`docs/plans/ready/`](docs/plans/ready/).
3. **Your pins** — the first unchecked `[ ]` under `## User pins` in
   [`docs/daily-log.md`](docs/daily-log.md).
4. **Roadmap** — the least-recently-worked category in [`docs/roadmap.md`](docs/roadmap.md).

**Current queue (next ~2 weeks)** — foundation first, then the family-facing must-haves
(full detail in [`docs/roadmap.md`](docs/roadmap.md#-planned-execution-order-next-2-weeks)):

1. Verification infra (tests + ruff + `make verify`) → 2. CI on PRs →
3. On This Day reaches the family → 4. Track Record scoreboard (verdicts + adjudication) →
5. Ask Dad persistence + citation links → 6. Mobile-friendly dashboard →
7. RAG faithfulness eval. After that it favors family/emotional-payoff items.

**Cadence:** review every couple of days — PRs deepen until you merge them. At 5 open
`daily/*` PRs it stands down until you clear the backlog.

**To steer it:** add a pin to [`docs/daily-log.md`](docs/daily-log.md) (beats the roadmap),
or drop a new `000N-*.md` plan into [`docs/plans/ready/`](docs/plans/ready/) (beats
everything). See [`docs/INDEX.md`](docs/INDEX.md) for the full documentation set.

---

*Built with BeautifulSoup, Playwright, scikit-learn, sentence-transformers, the local-llm-conductor, and D3.js.*
