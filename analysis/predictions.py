"""Track Record — extract falsifiable predictions from the corpus.

Passes each article through the conductor to extract claims about the future,
then optionally runs a second LLM pass to produce speculative verdicts.

Results are stored in ``data/analysis/predictions.json`` with each prediction
carrying a status field: ``pending``, ``vindicated``, ``wrong``, ``mixed``,
or ``unfalsifiable``. The family can override any LLM verdict by editing the
JSON directly — the ``verdict_source`` field distinguishes ``"llm"`` from
``"manual"``.

Fits the existing fingerprint-skip pattern used by all analysis modules.

Both passes are incremental. Extraction skips articles already in ``predictions.json``.
The verdict pass (plan 2026-12-02) judges only claims with no ``llm_verdict`` and
``pending`` ones last judged ``REJUDGE_PENDING_DAYS`` ago or more (``llm_verdict_at``);
settled verdicts are carried. A batch reply that can't be parsed is split in half and
retried down to single claims. For a full re-audit::

    python -m analysis.predictions --rejudge-all
"""

import json
import time
from datetime import date, datetime, timezone

from .conductor import PrivateContentError, assert_remote_allowed
from .llm_batching import extract_json
from .subject import Subject, load_subject
from .utils import (
    DATA_DIR,
    clean_text,
    load_articles,
    log,
    provenance_for_slugs,
    save_analysis,
)

CONDUCTOR_URL = "http://127.0.0.1:8080/v1"

# Who made the predictions comes from the subject file (roadmap #67), not from literals here.
SUBJECT = load_subject()

# Material first, task last (plan 2026-12-01): if a window truncates, it drops the oldest
# tokens, and those should be article text, not the instructions.
EXTRACT_PROMPT = """You are analyzing {a_outlet} article by {author}. The article comes first; your instructions follow it.

---
ARTICLE TITLE: {title}
ARTICLE DATE: {date}

{body}

---
TASK: Extract every falsifiable prediction or forward-looking claim from the article above.

IMPORTANT: The article was published on **{date}**. Only extract claims that are about the future RELATIVE TO THAT DATE. A statement like "inflation will rise" written in April 2021 is a prediction about what happens after April 2021.

For each prediction found, output a JSON object with:
- "claim": the prediction in his exact words (quote directly from the text — preserve his phrasing)
- "context": 1-sentence summary of what the article was arguing
- "prediction_date": "{date}" (the date this prediction was published — copy this exactly)
- "target_date_or_horizon": when this prediction should resolve (e.g. "2025", "within 5 years", "by end of decade", "near-term", "unspecified"). Be as specific as the text allows.
- "confidence_language": one of "hedged", "confident", or "certain" — based on how he phrased it. Look for hedging words ("may", "could", "might", "if") vs. confident language ("will", "is going to", "inevitably") vs. certain ("there is no doubt", "certainly").
- "topic": short topic label (e.g. "5G spectrum", "nuclear energy", "ESG governance", "inflation", "China trade", "Fed policy", "Tesla valuation")

Be thorough. Look for:
- Explicit forecasts ("X will happen")
- Implied predictions ("this trend is unsustainable" = predicting reversal)
- Conditional predictions ("if X, then Y will follow")
- Market/economic calls ("this stock is overvalued" = predicting decline)
- Policy predictions ("this regulation will backfire")

If an article contains NO falsifiable predictions, return an empty array [].

Return ONLY a JSON array. No commentary, no markdown fences."""

VERDICT_PROMPT = """You are auditing predictions made by {author} in {outlet} articles. The predictions come first; your instructions follow them.

Current date: {current_date}

---
PREDICTIONS TO AUDIT:
{predictions}

---
TASK: Your job is to determine whether each prediction turned out to be RIGHT, WRONG, or remains unresolved.

IMPORTANT INSTRUCTIONS:
- Use your knowledge of what actually happened in the world to verify each prediction.
- The "prediction_date" tells you WHEN he made the call. Judge based on what happened AFTER that date.
- Be rigorous: a prediction is "vindicated" only if the core claim came true, not just tangentially related events.
- A prediction is "wrong" if events clearly contradicted it.
- Use "mixed" if he was partially right — e.g., right direction but wrong magnitude, or right short-term but wrong long-term.
- Use "pending" ONLY if the prediction is about a future date that hasn't arrived yet (after {current_date}) or if you genuinely cannot determine the outcome.
- Use "unfalsifiable" for claims too vague to ever judge.

For each prediction, output a JSON object with:
- "claim": (echo back the claim exactly as given)
- "verdict": one of "pending", "vindicated", "wrong", "mixed", "unfalsifiable"
- "verdict_reasoning": 2-4 sentences explaining what actually happened and why the prediction was right/wrong. Cite specific real-world events, data, or outcomes.
- "verdict_confidence": "low", "medium", or "high" — how confident you are in this assessment

Return ONLY a JSON array with one object per prediction, in order. No prose before or after it."""


def extract_prompt(subject: Subject, *, title: str, date: str, body: str) -> str:
    """The per-article prediction-extraction prompt for *subject*."""
    return EXTRACT_PROMPT.format(
        a_outlet=subject.a_outlet, author=subject.name, title=title, date=date, body=body
    )


def verdict_prompt(subject: Subject, *, current_date: str, predictions: str) -> str:
    """The verdict (audit) prompt for a batch of *subject*'s predictions."""
    return VERDICT_PROMPT.format(
        author=subject.name,
        outlet=subject.outlet,
        current_date=current_date,
        predictions=predictions,
    )


def _get_client():
    try:
        from openai import OpenAI
    except ImportError:
        raise ImportError("openai package not installed. Run: pip install -e '.[analyze]'")
    return OpenAI(base_url=CONDUCTOR_URL, api_key="local")


class Reply(str):
    """Reply text that also carries the completion's ``finish_reason``.

    A ``str`` to every existing caller of ``_call``. ``_call`` stays the single seam that
    tests and the T3 guard hook. ``finish_reason`` ("stop", "length", or ``None`` when unknown)
    is only read when a reply can't be parsed, to tell a cut-off reply from an ignored prompt.
    """

    finish_reason: str | None = None

    def __new__(cls, text: str, finish_reason: str | None = None):
        obj = super().__new__(cls, text)
        obj.finish_reason = finish_reason
        return obj


def _call(
    client,
    prompt: str,
    max_tokens: int = 4096,
    tier: int = 2,
    sources: list[dict] | None = None,
) -> str:
    """Call the conductor and return the reply as a ``Reply``.

    ``sources`` declares the corpus material inside ``prompt``.

    Tier 3 is the only tier that leaves this machine, so it is the only one that has to
    know what it is carrying: the guard runs before the retry loop and refuses outright
    (see ``analysis.conductor.assert_remote_allowed``). Local tiers need no declaration.
    """
    extra = {"tier": tier, "function": "text"}
    if tier >= 3:
        assert_remote_allowed(sources)
        extra["allow_remote"] = True
    for attempt in range(3):
        try:
            response = client.chat.completions.create(
                model="auto",
                max_tokens=max_tokens,
                messages=[{"role": "user", "content": prompt}],
                extra_body=extra,
            )
            choice = response.choices[0]
            return Reply(choice.message.content or "", getattr(choice, "finish_reason", None))
        except Exception as exc:
            if attempt < 2:
                log.warning("    Retry %d/3 after error: %s", attempt + 1, exc)
                time.sleep(5 * (attempt + 1))
            else:
                raise


def _extract_predictions(client, article: dict, tier: int = 2) -> list[dict]:
    """Extract predictions from a single article."""
    body = clean_text(article.get("body", ""))
    words = body.split()
    if len(words) > 3000:
        body = " ".join(words[:3000]) + "..."

    prompt = extract_prompt(
        SUBJECT,
        title=article.get("title", "Untitled"),
        date=article.get("date", "unknown"),
        body=body,
    )

    text = _call(client, prompt, max_tokens=2048, tier=tier, sources=[article])

    parsed = extract_json(text, kind="array")
    if parsed is None:
        _log_unparsed(f"extraction for {article.get('slug', '?')}", text)
        return []
    predictions = [p for p in parsed if isinstance(p, dict) and p.get("claim")]

    # Tag each prediction with source article metadata
    for p in predictions:
        p["article_slug"] = article.get("slug", "")
        p["article_title"] = article.get("title", "")
        p["article_date"] = article.get("date", "")
        p["article_url"] = article.get("url", "")
        # Ensure prediction_date is set (LLM should echo it, but fallback to article date)
        if not p.get("prediction_date"):
            p["prediction_date"] = article.get("date", "")
        p["status"] = "pending"
        p["verdict_source"] = None
        p["verdict_reasoning"] = None

    return predictions


def _log_unparsed(what: str, text: str) -> None:
    """Leave enough of an unparseable reply to diagnose it: cut off, fenced, or ignored?"""
    log.warning(
        "    %s: reply not valid JSON (finish_reason=%s, %d chars); head=%r tail=%r",
        what, getattr(text, "finish_reason", None), len(text), text[:120],
        text[-120:] if len(text) > 120 else "",
    )


VERDICTS = ("pending", "vindicated", "wrong", "mixed", "unfalsifiable")
VERDICT_BATCH_SIZE = 15

# A claim the model called "pending" is asked again once this many days have passed since
# it was last judged. ``target_date_or_horizon`` is free text ("within 5 years"), so "the
# horizon has passed" can't be computed; time since the last judgement can (plan 2026-12-02).
REJUDGE_PENDING_DAYS = 28


def _needs_verdict(p: dict, today: date, rejudge_all: bool = False) -> bool:
    """Should the verdict pass (re-)judge this claim? Pure: reads ``p``, never writes it.

    Unjudged → yes. Settled (any non-``pending`` ``llm_verdict``) → never. ``pending`` →
    once ``llm_verdict_at`` is ``REJUDGE_PENDING_DAYS`` old. A verdict with no stamp is
    stamped "today" by ``_run_verdicts`` before this is asked, so it reads as fresh.
    """
    if rejudge_all or not p.get("llm_verdict"):
        return True
    if p["llm_verdict"] != "pending":
        return False
    stamp = p.get("llm_verdict_at")
    try:
        judged = date.fromisoformat(stamp[:10])  # tolerates a full datetime stamp
    except (TypeError, ValueError):
        return True  # unreadable stamp: re-judge rather than freeze the claim forever
    return (today - judged).days >= REJUDGE_PENDING_DAYS


def _claim_key(claim) -> str:
    """Match key for a claim echoed back by the model: letters and digits only, casefolded.

    Models un-glue the corpus's glued words and straighten its curly quotes and dashes when
    they echo a claim; 14 of the 30 claims that never got a verdict contain such characters.
    """
    return "".join(ch for ch in str(claim or "").casefold() if ch.isalnum())


def _judge_batch(client, batch: list[dict], today: date, tier: int) -> int:
    """Judge ``batch`` in one call, then retry whatever the reply left unanswered.

    A reply cut off mid-array (salvaged by ``extract_json``) answers only its head: the
    rest is asked again as one smaller batch. An unparseable reply answers nothing: the
    batch is split in half and each half retried, down to single claims. Every retry is
    strictly smaller, so this ends. Returns how many single claims still got no verdict;
    those keep whatever they had before and are retried next run.
    """
    claims_text = json.dumps(
        [{"claim": p["claim"],
          "prediction_date": p.get("prediction_date") or p["article_date"],
          "article_title": p.get("article_title", ""),
          "topic": p.get("topic", ""),
          "target_date_or_horizon": p.get("target_date_or_horizon", ""),
          "confidence_language": p.get("confidence_language", "")}
         for p in batch],
        indent=2,
        ensure_ascii=False,
    )
    prompt = verdict_prompt(SUBJECT, current_date=today.isoformat(), predictions=claims_text)
    try:
        text = _call(
            client,
            prompt,
            max_tokens=4096,
            tier=tier,
            sources=provenance_for_slugs(p.get("article_slug", "") for p in batch),
        )
    except PrivateContentError:
        raise  # a privacy refusal is a decision, not an outage: stay loud
    except Exception as exc:
        # The conductor is down or erroring (``_call`` already retried 3 times). Splitting
        # won't help, and raising would throw away every verdict this run has judged.
        log.warning("    verdict batch of %d failed: %s; will retry next run", len(batch), exc)
        return len(batch)

    verdicts = extract_json(text, kind="array")
    if verdicts is None:
        # A one-claim batch is often answered with a bare object instead of an array.
        lone = extract_json(text, kind="object")
        verdicts = [lone] if lone is not None else []
    if not verdicts:
        _log_unparsed(f"verdict batch of {len(batch)}", text)

    # Match verdicts back to predictions by claim text, ignoring case, spacing and
    # punctuation (see ``_claim_key``).
    answers = [v for v in verdicts if isinstance(v, dict)]
    verdict_map = {_claim_key(v.get("claim")): v for v in answers}
    unanswered = []
    for p in batch:
        v = verdict_map.get(_claim_key(p["claim"]))
        if v is None and len(batch) == 1 and len(answers) == 1:
            v = answers[0]  # one claim asked, one answer given: a paraphrased echo is still it
        if v and v.get("verdict") in VERDICTS:
            p["llm_verdict"] = v["verdict"]
            p["llm_verdict_reasoning"] = v.get("verdict_reasoning", "")
            p["llm_verdict_confidence"] = v.get("verdict_confidence", "low")
            p["llm_verdict_at"] = today.isoformat()
            # Keep status as pending — LLM verdict is advisory, not authoritative
            p["verdict_source"] = "llm"
            p["verdict_reasoning"] = v.get("verdict_reasoning", "")
        else:
            unanswered.append(p)

    if not unanswered:
        return 0
    if len(batch) == 1:
        log.warning("    verdict failed for claim %r; will retry next run", batch[0]["claim"][:80])
        return 1
    if len(unanswered) < len(batch):
        # Partly answered (typically cut off by max_tokens): ask again about the rest.
        return _judge_batch(client, unanswered, today, tier)
    mid = len(batch) // 2
    return _judge_batch(client, batch[:mid], today, tier) + _judge_batch(client, batch[mid:], today, tier)


def _run_verdicts(
    client,
    predictions: list[dict],
    tier: int = 2,
    today: date | None = None,
    rejudge_all: bool = False,
) -> list[dict]:
    """Run the LLM verdict pass over the claims that need it (see ``_needs_verdict``).

    Settled claims are carried untouched, so a weekly run that adds one article judges
    only that article's claims. ``rejudge_all`` asks the model about every claim again.
    Only the ``llm_*`` fields are written; ``human_verdict`` / ``evidence_verdict`` and
    ``status`` are never touched.
    """
    if not predictions:
        return predictions
    today = today or datetime.now(timezone.utc).date()

    # Verdicts from before llm_verdict_at existed: treat as judged today, so this change
    # does not trigger the one-time full re-judge it exists to prevent.
    for p in predictions:
        if p.get("llm_verdict") and not p.get("llm_verdict_at"):
            p["llm_verdict_at"] = today.isoformat()

    selected = [p for p in predictions if _needs_verdict(p, today, rejudge_all)]
    total_batches = (len(selected) + VERDICT_BATCH_SIZE - 1) // VERDICT_BATCH_SIZE
    failed = 0
    for start in range(0, len(selected), VERDICT_BATCH_SIZE):
        log.debug("  Verdict batch %d/%d...", start // VERDICT_BATCH_SIZE + 1, total_batches)
        failed += _judge_batch(client, selected[start:start + VERDICT_BATCH_SIZE], today, tier)

    log.info(
        "verdicts: judged %d, carried %d, failed %d",
        len(selected) - failed, len(predictions) - len(selected), failed,
    )
    return predictions


def _save_partial(predictions, articles, include_verdicts, duration):
    """Save current progress so it survives crashes."""
    result = {
        "generated": datetime.now(timezone.utc).isoformat(),
        "num_articles": len(articles),
        "num_predictions": len(predictions),
        "duration_s": round(duration, 1),
        "include_verdicts": include_verdicts,
        "partial": True,
        "aggregate": {},
        "predictions": predictions,
    }
    save_analysis("predictions.json", result)
    log.debug("    [checkpoint: %d predictions saved]", len(predictions))


def run(
    articles: list[dict] | None = None,
    include_verdicts: bool = True,
    router: str = "conductor_local",
    rejudge_all: bool = False,
) -> dict:
    """Extract predictions from the corpus and optionally run LLM verdicts.

    Args:
        articles: Pre-loaded article list, or None to load from disk.
        include_verdicts: If True, run a second LLM pass for advisory verdicts.
        router: "conductor_local" (Tier 2, free) or "conductor_remote" (Tier 3).
        rejudge_all: Ask the model about every claim again, not just the ones that need it.
    """
    if articles is None:
        articles = load_articles()

    if not articles:
        raise ValueError("No articles to analyze. Run `make scrape` first.")

    tier = 2 if router == "conductor_local" else 3
    tier_label = "T2 local (free)" if tier == 2 else "T3 remote (OpenRouter — costs money)"
    log.info("Prediction extraction: %d articles via %s", len(articles), tier_label)

    client = _get_client()
    run_start = time.time()

    # Resume from prior run if one exists (skip already-processed articles)
    pred_path = DATA_DIR / "analysis" / "predictions.json"
    all_predictions = []
    done_slugs = set()
    if pred_path.exists():
        try:
            prior = json.loads(pred_path.read_text())
            all_predictions = prior.get("predictions", [])
            done_slugs = {p.get("article_slug") for p in all_predictions}
            if done_slugs:
                log.info(
                    "  Resuming: %d articles already processed, %d predictions cached",
                    len(done_slugs), len(all_predictions),
                )
        except (json.JSONDecodeError, KeyError):
            pass

    for i, article in enumerate(articles, 1):
        slug = article.get("slug", "")
        if slug and slug in done_slugs:
            continue
        log.debug(
            "  [%d/%d] %s...", i, len(articles), article.get("title", "Untitled")[:60]
        )
        try:
            preds = _extract_predictions(client, article, tier=tier)
        except Exception as exc:
            log.warning("    ✗ Failed: %s", exc)
            continue
        if preds:
            log.debug("    → %d prediction(s) found", len(preds))
        all_predictions.extend(preds)

        # Save incrementally every 10 articles so progress isn't lost
        if i % 10 == 0:
            _save_partial(all_predictions, articles, include_verdicts=False, duration=time.time() - run_start)

    log.info(
        "Extracted %d predictions from %d articles", len(all_predictions), len(articles)
    )

    if include_verdicts and all_predictions:
        log.info("Running LLM verdict pass (advisory only — clearly labeled)...")
        all_predictions = _run_verdicts(client, all_predictions, tier=tier, rejudge_all=rejudge_all)

    duration = round(time.time() - run_start, 1)

    # Compute aggregate stats
    by_topic = {}
    by_confidence = {}
    by_year = {}
    for p in all_predictions:
        topic = p.get("topic", "other")
        by_topic[topic] = by_topic.get(topic, 0) + 1
        conf = p.get("confidence_language", "unknown")
        by_confidence[conf] = by_confidence.get(conf, 0) + 1
        year = (p.get("article_date") or "")[:4]
        if year:
            by_year[year] = by_year.get(year, 0) + 1

    llm_verdicts_summary = {}
    for p in all_predictions:
        v = p.get("llm_verdict", "pending")
        llm_verdicts_summary[v] = llm_verdicts_summary.get(v, 0) + 1

    result = {
        "generated": datetime.now(timezone.utc).isoformat(),
        "num_articles": len(articles),
        "num_predictions": len(all_predictions),
        "duration_s": duration,
        "include_verdicts": include_verdicts,
        "aggregate": {
            "by_topic": dict(sorted(by_topic.items(), key=lambda x: -x[1])),
            "by_confidence": by_confidence,
            "by_year": dict(sorted(by_year.items())),
            "llm_verdicts": llm_verdicts_summary,
        },
        "predictions": all_predictions,
    }

    path = save_analysis("predictions.json", result)
    log.info("Predictions saved to %s (%ss)", path, duration)
    log.info("  %d predictions across %d topics", len(all_predictions), len(by_topic))
    if llm_verdicts_summary:
        log.info("  LLM verdicts: %s", llm_verdicts_summary)

    return result


def main(argv: list[str] | None = None) -> dict:
    """``python -m analysis.predictions [--rejudge-all] [--remote]``"""
    import argparse

    parser = argparse.ArgumentParser(prog="python -m analysis.predictions", description=__doc__.split("\n")[0])
    parser.add_argument("--rejudge-all", action="store_true",
                        help="re-judge every claim, not just new and stale-pending ones")
    parser.add_argument("--remote", action="store_true",
                        help="use T3 (OpenRouter via the conductor; costs money)")
    args = parser.parse_args(argv)
    return run(router="conductor_remote" if args.remote else "conductor_local",
               rejudge_all=args.rejudge_all)


if __name__ == "__main__":
    main()
