"""Psychoanalytic author profile — map-reduce LLM analysis.

All LLM calls route through the local-llm-conductor at
http://127.0.0.1:8080/v1 using its OpenAI-compatible API.

Routing modes:
  conductor_local   → Tier 2 (local Ollama reasoning model) — free
  conductor_remote  → Tier 3 (remote model via OpenRouter) — costs money

The conductor classifies and picks the actual model; this module just asks
for ``function="text"`` and the requested tier.
"""

import hashlib
import json
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from .conductor import assert_remote_allowed
from .llm_batching import estimate_tokens, extract_json, pack
from .subject import Subject, load_subject
from .utils import (
    ANALYSIS_DIR,
    DATA_DIR,
    clean_text,
    load_articles,
    log,
    provenance_for_slugs,
    save_analysis,
)

CONDUCTOR_URL = "http://127.0.0.1:8080/v1"
RUNS_LOG = DATA_DIR / "analysis" / "runs.jsonl"
# One parsed map analysis per article (roadmap #68). Gitignored: machine-local runtime state.
MAP_CACHE_PATH = DATA_DIR / "analysis" / "psychoprofile_map_cache.jsonl"

# Who the profile is about comes from the subject file (roadmap #67), not from literals here.
SUBJECT = load_subject()

# The map prompt is header → articles → task. The task comes *last* so that if a window
# truncates (Ollama drops the oldest tokens), it cuts material, never the instructions.
MAP_HEADER_TEMPLATE = """You are analyzing the writing of {author}, {author_description}. The articles come first; your instructions follow them.

---
ARTICLES:
"""

MAP_TASK = """

---
TASK: Analyze each of the {count} article(s) above. For each article, extract:

1. **Core intellectual concerns**: What is this article fundamentally about? What problem or question drives it?
2. **Argumentative style**: How does the author build the case? (data-driven, historical analogy, contrarian takedown, policy critique, etc.)
3. **Rhetorical devices**: Notable patterns in how the author writes (rhetorical questions, use of irony, appeals to authority, marshaling of evidence)
4. **Values expressed**: What does this article reveal about what the author thinks matters?
5. **Emotional register**: What's the emotional tone? (passionate advocacy, cool analysis, frustrated critique, celebratory, concerned warning, etc.)

Respond with ONLY a JSON array containing exactly {count} object(s), one per article, in order. Each object has the keys "title", "concerns", "argumentative_style", "rhetorical_devices", "values", "emotional_register". Do not summarize the articles, and write no prose before or after the array."""

REDUCE_PROMPT = """You are synthesizing a comprehensive intellectual and psychological profile of {author}, based on detailed analyses of {count} {outlet} articles he wrote between {date_range}.

Below are per-article analyses. Synthesize them into a rich, nuanced profile covering:

1. **Dominant intellectual preoccupations**: What are the 4-6 big questions or themes he returns to obsessively? Not just topics, but the underlying *questions* that seem to drive him.

2. **Rhetorical fingerprint**: How does he characteristically argue? What's his signature style? Does he have verbal tics or recurring structural patterns?

3. **Relationship to evidence and authority**: How does he use data, studies, and expert opinion? Is he deferential to consensus or a contrarian? Does he build bottom-up from data or top-down from principles?

4. **Emotional register**: What emotions drive his writing? Where does he get passionate? Where detached? What makes him angry? What gives him hope?

5. **Core values and worldview**: What does he fundamentally believe about how the world works? About technology? About institutions? About truth?

6. **Psychological fixations**: What does he return to again and again in ways that feel almost compulsive? What arguments does he seem to *need* to make?

7. **Intellectual evolution**: How has his thinking changed over time? Are there shifts in emphasis or new concerns that emerge?

8. **Blind spots and tensions**: What does he seem to avoid or miss? Are there internal contradictions in his worldview?

Write this as a compelling narrative — imagine you're writing a profile for The New Yorker about the mind behind these articles. Be specific: cite particular articles and patterns. Be psychologically insightful without being reductive.

Also provide a structured assessment with numerical scores (1-10) for these dimensions:
- Curiosity (breadth of intellectual interests)
- Contrarianism (willingness to challenge consensus)
- Technical depth (comfort with quantitative/technical material)
- Polemicism (tendency toward strong advocacy positions)
- Empathy (engagement with human impact)
- Rigor (evidentiary standards)
- Wit (humor, irony, rhetorical flair)
- Urgency (sense of stakes and timeliness)

---
PER-ARTICLE ANALYSES:
{analyses}"""


def map_header(subject: Subject) -> str:
    """The map prompt's opening, naming *subject*."""
    return MAP_HEADER_TEMPLATE.format(
        author=subject.name, author_description=subject.description
    )


def reduce_prompt(subject: Subject, *, count: int, date_range: str, analyses: str) -> str:
    """The reduce (synthesis) prompt for *subject*."""
    return REDUCE_PROMPT.format(
        author=subject.name,
        outlet=subject.outlet,
        count=count,
        date_range=date_range,
        analyses=analyses,
    )


def profile_md_head(subject: Subject, *, count: int, date_range: str) -> str:
    """The title and provenance line of ``psychoprofile.md``."""
    return (
        f"# Psychoanalytic Author Profile: {subject.name}\n\n"
        f"*Based on analysis of {count} {subject.outlet} articles ({date_range})*\n\n"
    )


MAP_HEADER = map_header(SUBJECT)


# ---------------------------------------------------------------------------
# Client setup
# ---------------------------------------------------------------------------

def _get_conductor_client():
    """Initialize OpenAI-compatible conductor client."""
    try:
        from openai import OpenAI
    except ImportError:
        raise ImportError("openai package not installed. Run: pip install -e '.[analyze]'")
    return OpenAI(base_url=CONDUCTOR_URL, api_key="local")


def _call_conductor(client, prompt: str, max_tokens: int, tier: int) -> tuple[str, int, int, str]:
    """Call via conductor OpenAI-compatible endpoint.

    Returns (text, input_tokens, output_tokens, model_used). The conductor
    picks the actual model based on tier + function="text"; we capture which
    one it ended up choosing for the run record.
    """
    response = client.chat.completions.create(
        model="auto",  # ignored — conductor classifies on (tier, function)
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}],
        extra_body={"tier": tier, "function": "text"},
    )
    text = response.choices[0].message.content or ""
    usage = response.usage
    # The conductor injects {"conductor": {"model_used": "..."}} into the response.
    # The OpenAI SDK exposes unknown fields via model_extra (pydantic v2).
    extra = getattr(response, "model_extra", None) or {}
    conductor_meta = extra.get("conductor") or {}
    model_used = conductor_meta.get("model_used") or response.model or "unknown"
    return text, usage.prompt_tokens, usage.completion_tokens, model_used


# ---------------------------------------------------------------------------
# Run logging
# ---------------------------------------------------------------------------

def _log_run(entry: dict) -> None:
    """Append a run record to runs.jsonl."""
    RUNS_LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(RUNS_LOG, "a") as f:
        f.write(json.dumps(entry) + "\n")


# ---------------------------------------------------------------------------
# Core helpers
# ---------------------------------------------------------------------------

# Measured 2026-12-14 (plan 2026-12-01): the conductor's T2 `gemma4:12b-it-qat` served
# prompts up to ~3.4k real tokens. Longer ones came back from the fallback `gemma4:e4b`,
# whose ~2,048-token window kept only the tail. The plan's suggested 6,000 *estimated* tokens is
# ~5.1k real, which would still land there. 3,000 estimated (≈2.5k real; estimate_tokens
# runs ~15–20% high) leaves room for the reply in a 4k window. Raise it if the conductor
# gets a bigger num_ctx.
PROMPT_TOKEN_BUDGET = 3000

# Article separator in the formatted batch.
_SEPARATOR = "\n\n---\n\n"
# Reply-head/tail length kept for a failed batch.
_SNIPPET = 120


def _overhead_tokens(count: int) -> int:
    """Tokens the prompt spends on everything except article text."""
    return estimate_tokens(MAP_HEADER + MAP_TASK.format(count=count))


def _article_block(article: dict, max_tokens: int | None = None) -> str:
    """One article as it appears in the map prompt, trimmed to ``max_tokens`` if given."""
    head = f"### {article.get('title', 'Untitled')} ({article.get('date', 'unknown date')})\n\n"
    text = clean_text(article.get("body", ""))
    if max_tokens is not None:
        max_chars = max(max_tokens * 4 - len(head) - len(_SEPARATOR), 0)
        if len(text) > max_chars:
            cut = text.rfind(" ", 0, max_chars - 3)
            text = text[: cut if cut > 0 else max(max_chars - 3, 0)] + "..."
    return head + text


def _article_cap() -> int:
    """Tokens available for article text in one batch, and so the most one article may take.

    The count-dependent part of the task text grows by a few characters with the batch
    size, so a 10-token slack covers batches of any size.
    """
    return PROMPT_TOKEN_BUDGET - _overhead_tokens(1) - 10


def _map_batches(articles: list[dict]) -> list[list[dict]]:
    """Group articles into map batches whose prompts fit ``PROMPT_TOKEN_BUDGET``.

    Each article is costed at its trimmed block plus separator, and trimming already
    caps that at the batch room, so a long article goes alone without a warning.
    """
    cap = _article_cap()
    return pack(
        articles,
        budget=cap,
        size_of=lambda a: estimate_tokens(_article_block(a, cap) + _SEPARATOR),
    )


def _format_batch(batch: list[dict]) -> str:
    """Format a batch of articles for the map prompt."""
    cap = _article_cap()
    return _SEPARATOR.join(_article_block(a, cap) for a in batch)


def _map_prompt(batch: list[dict]) -> str:
    """The full map prompt for one batch: header, articles, then the task."""
    return MAP_HEADER + _format_batch(batch) + MAP_TASK.format(count=len(batch))


def _parse_map_reply(text: str) -> list[dict] | None:
    """The per-article analyses in a map reply, or ``None`` if there are none."""
    parsed = extract_json(text, kind="array")
    analyses = [a for a in parsed or [] if isinstance(a, dict)]
    return analyses or None


def _failure_record(batch: list[dict], reply: str) -> dict:
    return {
        "slugs": [a.get("slug", a.get("title", "?")) for a in batch],
        "reply_head": reply[:_SNIPPET],
        "reply_tail": reply[-_SNIPPET:] if len(reply) > _SNIPPET else "",
    }


# ---------------------------------------------------------------------------
# Map cache (roadmap #68)
# ---------------------------------------------------------------------------

# Bump to discard every cached analysis without touching the prompt text.
MAP_CACHE_VERSION = 1

# Models whose map replies are used for the run but never cached, and whose stored entries
# are misses. ``gemma4:e4b`` is the conductor's T2 fallback: its ~2,048-token window keeps
# only a prompt's tail (architecture.md, *Context-safe batches*), so its analysis of an
# article may rest on part of it. Caching it would keep that for good.
UNCACHED_MODELS = frozenset({"gemma4:e4b"})

# The keys MAP_TASK asks for in each per-article object.
MAP_KEYS = ("title", "concerns", "argumentative_style", "rhetorical_devices", "values",
            "emotional_register")


def _title_key(text: str) -> str:
    folded = unicodedata.normalize("NFKC", str(text)).casefold()
    return "".join(ch for ch in folded if ch.isalnum())


def _attributable(batch: list[dict], analyses: list[dict]) -> bool:
    """Whether ``analyses[i]`` is safely ``batch[i]``'s analysis, so it may be cached.

    One object per article, each with every key the task asks for, and each naming its
    own article. The model echoes the block heading, so a title may carry the date or be
    cut short: either containing the other counts as a match.
    """
    if len(analyses) != len(batch):
        return False
    for article, analysis in zip(batch, analyses):
        if not all(k in analysis for k in MAP_KEYS):
            return False
        want = _title_key(article.get("title", "Untitled"))
        got = _title_key(analysis.get("title", ""))
        if not (want and got and (want in got or got in want)):
            return False
    return True


class MapCache:
    """Append-only JSONL of map analyses, one per article.

    The key is what the model was shown for that article (its trimmed prompt block) plus
    the prompt templates (the header names the subject), the tier and
    ``MAP_CACHE_VERSION``. Editing an article or the prompt misses; renaming a slug or
    regrouping batches does not. A budget change misses only for articles whose trimmed
    text changes. Only uncached articles are batched, so a new article never re-maps the
    already-analysed articles it would have shared a batch with.
    """

    def __init__(self, path, tier: int):
        self.path = Path(path)
        self.tier = tier
        self._entries: dict[str, dict] = {}
        if self.path.exists():
            for line in self.path.read_text().splitlines():
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue  # a line torn by a killed run
                if (
                    isinstance(entry, dict)
                    and isinstance(entry.get("key"), str)
                    and isinstance(entry.get("analysis"), dict)
                    and isinstance(entry.get("model"), str)
                ):
                    self._entries[entry.pop("key")] = entry

    def key(self, article: dict) -> str:
        material = "\n".join([
            str(MAP_CACHE_VERSION),
            str(self.tier),
            MAP_HEADER,
            MAP_TASK,
            _article_block(article, _article_cap()),
        ])
        return hashlib.sha256(material.encode()).hexdigest()

    def get(self, article: dict) -> dict | None:
        """``{"analysis", "model"}`` for *article*, or ``None``."""
        entry = self._entries.get(self.key(article))
        if entry is None or entry["model"] in UNCACHED_MODELS:
            return None
        return entry

    def put(self, article: dict, analysis: dict, model: str) -> None:
        key = self.key(article)
        entry = {"analysis": analysis, "model": model}
        self._entries[key] = entry
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a+b") as f:
            # A killed run can leave a torn last line; start a fresh one so this entry
            # isn't glued onto it and lost.
            f.seek(0, 2)
            if f.tell():
                f.seek(-1, 2)
                if f.read(1) != b"\n":
                    f.write(b"\n")
            f.write((json.dumps({"key": key, **entry}) + "\n").encode())


def estimate_cost(articles: list[dict]) -> dict:
    """Estimate API cost without making calls."""
    batches = _map_batches(articles)
    total_input_chars = sum(len(_map_prompt(b)) for b in batches)
    input_tokens = total_input_chars / 4
    output_tokens = len(batches) * 2000
    reduce_input = output_tokens + len(reduce_prompt(SUBJECT, count=0, date_range="", analyses=""))
    reduce_output = 4000
    total_input = input_tokens + reduce_input
    total_output = output_tokens + reduce_output
    cost = (total_input * 3 + total_output * 15) / 1_000_000
    return {
        "num_batches": len(batches),
        "est_input_tokens": int(total_input),
        "est_output_tokens": int(total_output),
        "est_cost_usd": round(cost, 2),
    }


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def run(
    articles: list[dict] | None = None,
    dry_run: bool = False,
    router: str = "conductor_local",  # "conductor_local" | "conductor_remote"
    corpus_fingerprint: str = "",
) -> dict:
    """Run the psychoanalytic profile analysis.

    Args:
        articles: Pre-loaded article list, or None to load from disk.
        dry_run: Estimate cost only, no API calls.
        router: "conductor_local" (Tier 2, free) or "conductor_remote" (Tier 3).
    """
    if router not in ("conductor_local", "conductor_remote"):
        raise ValueError(
            f"router must be 'conductor_local' or 'conductor_remote', got {router!r}"
        )

    if articles is None:
        articles = load_articles()

    if not articles:
        raise ValueError("No articles to analyze. Run `make scrape` first.")

    tier = 2 if router == "conductor_local" else 3
    cache = MapCache(MAP_CACHE_PATH, tier)
    cached = [cache.get(a) for a in articles]
    uncached = [a for a, hit in zip(articles, cached) if hit is None]
    hits = len(articles) - len(uncached)

    cost = estimate_cost(uncached)
    log.info(
        "Psychoprofile analysis: %d articles (%d cached) — %d to map in %d batches",
        len(articles), hits, len(uncached), cost["num_batches"],
    )

    if router == "conductor_local":
        log.info("Routing: conductor Tier 2 (local LLM) — cost: ~$0.00")
    else:
        log.info(
            "Routing: conductor Tier 3 (remote) — est. ~$%.2f (depends on T3 chain pick)",
            cost["est_cost_usd"],
        )

    if dry_run:
        log.info("Dry run — no API calls made.")
        return {"dry_run": True, **cost, "map_cache_hits": hits}

    if tier >= 3:
        # Every article goes into some map prompt. Accepted ingest documents are private by
        # default, so a remote run must clear the whole set before anything leaves the box.
        assert_remote_allowed(provenance_for_slugs(a.get("slug", "") for a in articles))
    client = _get_conductor_client()
    models_used: set[str] = set()

    def call(prompt: str, max_tokens: int) -> tuple[str, int, int, str]:
        text, in_tok, out_tok, model_used = _call_conductor(
            client, prompt, max_tokens, tier
        )
        models_used.add(model_used)
        return text, in_tok, out_tok, model_used

    run_start = time.time()
    batches = _map_batches(uncached)
    total_input_tokens = 0
    total_output_tokens = 0
    failed_batches = []
    # slots[i] holds the analyses that go at article i's place in corpus order.
    slots: list[list[dict]] = [[hit["analysis"]] if hit else [] for hit in cached]
    models_used.update(hit["model"] for hit in cached if hit)
    position = {id(a): i for i, a in enumerate(articles)}

    def map_call(batch: list[dict]) -> tuple[list[dict] | None, str]:
        nonlocal total_input_tokens, total_output_tokens
        response_text, in_tok, out_tok, model_used = call(_map_prompt(batch), 4096)
        total_input_tokens += in_tok
        total_output_tokens += out_tok
        log.debug("    tokens: %s in / %s out", f"{in_tok:,}", f"{out_tok:,}")
        analyses = _parse_map_reply(response_text)
        if analyses is not None:
            keep(batch, analyses, model_used)
        return analyses, response_text

    def keep(batch: list[dict], analyses: list[dict], model_used: str) -> None:
        """Place a parsed reply in corpus order, caching it if it maps 1:1 onto *batch*.

        The prompt asks for one object per article, in order. A reply that can't be
        pinned to its articles that way (see ``_attributable``) is still used this run,
        but none of it is cached, so the batch is mapped again next run. So is a reply
        from a model in ``UNCACHED_MODELS``.
        """
        if _attributable(batch, analyses):
            for article, analysis in zip(batch, analyses):
                slots[position[id(article)]].append(analysis)
                if model_used not in UNCACHED_MODELS:
                    cache.put(article, analysis, model_used)
        else:
            slots[position[id(batch[0])]].extend(analyses)

    # Map phase. A batch whose reply can't be parsed is retried once at half size (a
    # single-article batch is retried as-is). What still fails is recorded in
    # failed_batches and never passed to the reduce phase as an "analysis".
    parsed_batches = 0
    for i, batch in enumerate(batches, 1):
        log.debug("  Map phase: batch %d/%d (%d articles)...", i, len(batches), len(batch))
        analyses, reply = map_call(batch)
        if analyses is not None:
            parsed_batches += 1
            continue
        log.warning("    batch %d reply not parseable; retrying at half size", i)
        mid = (len(batch) + 1) // 2
        halves = [batch[:mid], batch[mid:]] if len(batch) > 1 else [batch]
        rescued = True
        for half in halves:
            analyses, reply = map_call(half)
            if analyses is None:
                rescued = False
                failed_batches.append({"batch": i, **_failure_record(half, reply)})
                log.warning(
                    "    batch %d: %d article(s) failed after retry; reply head: %r",
                    i, len(half), reply[:_SNIPPET],
                )
        parsed_batches += rescued

    all_analyses = [a for slot in slots for a in slot]
    misses = len(uncached)
    log.info("  Map phase: parsed %d/%d batches", parsed_batches, len(batches))
    log.info("  Map cache: %d hit(s), %d miss(es)", hits, misses)
    log.info(
        "  Map phase complete: %s in / %s out tokens",
        f"{total_input_tokens:,}", f"{total_output_tokens:,}",
    )

    # Reduce phase
    log.info("  Reduce phase: synthesizing profile...")
    dates = [a.get("date", "") for a in articles if a.get("date")]
    date_range = f"{min(dates)[:10]} to {max(dates)[:10]}" if dates else "unknown"

    analyses_text = json.dumps(all_analyses, indent=2)
    if len(analyses_text) > 150_000:
        analyses_text = analyses_text[:150_000] + "\n... (truncated)"

    reduce_text = reduce_prompt(
        SUBJECT, count=len(articles), date_range=date_range, analyses=analyses_text
    )

    profile_text, in_tok, out_tok, _ = call(reduce_text, 8192)
    total_input_tokens += in_tok
    total_output_tokens += out_tok
    total_cost = (total_input_tokens * 3 + total_output_tokens * 15) / 1_000_000
    run_duration = round(time.time() - run_start, 1)

    log.debug("  Reduce phase: %s in / %s out", f"{in_tok:,}", f"{out_tok:,}")
    log.info(
        "  === TOTAL: $%.4f (%s in / %s out) in %ss ===",
        total_cost, f"{total_input_tokens:,}", f"{total_output_tokens:,}", run_duration,
    )

    # Extract dimension scores
    dimensions = {}
    import re
    for dim in ["curiosity", "contrarianism", "technical depth", "polemicism",
                "empathy", "rigor", "wit", "urgency"]:
        pattern = rf"{dim}[:\s]*(\d+)"
        match = re.search(pattern, profile_text, re.IGNORECASE)
        if match:
            dimensions[dim.replace(" ", "_")] = int(match.group(1))

    model_used_str = ", ".join(sorted(models_used)) if models_used else "unknown"

    result = {
        "model": model_used_str,
        "router": router,
        "num_articles": len(articles),
        "date_range": date_range,
        "profile_narrative": profile_text,
        "dimensions": dimensions,
        "per_article_analyses": all_analyses,
        "failed_batches": failed_batches,
        "map_cache": {"hits": hits, "misses": misses},
        "cost_estimate": cost,
        "actual_cost_usd": round(total_cost, 4),
    }

    # Log run
    _log_run({
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "module": "psychoprofile",
        "router": router,
        "model": model_used_str,
        "num_articles": len(articles),
        "input_tokens": total_input_tokens,
        "output_tokens": total_output_tokens,
        "cost_usd": round(total_cost, 4),
        "duration_s": run_duration,
        "map_cache_hits": hits,
        "map_cache_misses": misses,
        "corpus_fingerprint": corpus_fingerprint,
    })

    # Save JSON
    path = save_analysis("psychoprofile.json", result)
    log.info("Psychoprofile JSON saved to %s", path)

    # Save readable markdown
    md_path = ANALYSIS_DIR / "psychoprofile.md"
    md_content = profile_md_head(SUBJECT, count=len(articles), date_range=date_range)
    md_content += f"*Model: {model_used_str} via {router}*\n\n---\n\n"
    md_content += profile_text
    if dimensions:
        md_content += "\n\n---\n\n## Personality Dimensions\n\n"
        for dim, score in dimensions.items():
            bar = "█" * score + "░" * (10 - score)
            md_content += f"- **{dim.replace('_', ' ').title()}**: {bar} {score}/10\n"
    md_path.write_text(md_content)
    log.info("Psychoprofile narrative saved to %s", md_path)

    return result
