"""The weekly column runner (roadmap #45): this week's news to a verified, draftable email.

Wires the pieces that already exist, in the order the approved spec draws
(`docs/superpowers/specs/2026-09-07-next-phase-design.md`, Arc B)::

    headlines ─┐
               ├─► subject_selection.select ─► build_evidence_pack ─► compose_verified ─► render_html
    positions ─┘        (may be None)         (retrieve + relevance)  (generate + gate)

**Retrieval runs on the headline; the subject decides which passages stay.** Live, a
passage from an article with none of his claims on the subject must score
``pack_relevance.MIN_RELEVANCE`` against the subject's centroid in the article index. The
12-20 China column drifted onto oil without this. The pack keeps the dropped hits, and the
run record counts them.

It writes into the same gitignored ``data/cron/emails/`` as the other keepsakes, so
``delivery.latest_email_payload(kind="weekly-column")`` hands it to the Gmail draft (D9).

**Three outcomes, deliberately different in loudness** (the spec's failure modes):

- ``nothing``: no subject clears ``MIN_SCORE``. Exit 0, one line, **no email**.
- ``unverified``: every draft failed the citation gate. Exit 3 (not 1, which is what a crash
  exits with), and ``failed_weekly_column_<date>.json`` keeps the errors, the rejected draft
  and the pack. **No HTML is rendered.**
- ``verified``: ``weekly_column_<date>.html`` (the email) and ``weekly_column_<date>.json``
  (the selection, column and evidence pack it was checked against).

An empty headline list is a fourth case, ``no-headlines``, exit 2: the feed fetcher swallows
network errors and returns ``[]``, and reading that as "nothing to say" would skip the column
whenever the feeds are down (the same rule as ``subject_selection.main``).

**Every outcome appends one ``weekly_column.jsonl`` record, and only a ``verified`` one names
an email.** The draft path (``delivery``, ``file_from_log``) takes its file from the newest
record, never the newest file. A failed, quiet or feed-less week therefore withdraws last
week's column instead of leaving it to be drafted as this week's, and a backfill run cannot
pair one week's subject line with another week's body.

Every input is an injected seam, so ``run`` is tested offline. Live, ``main`` uses the feeds,
the pinned ``sbert-mpnet-v2`` embedder, ``semantic_search`` retrieval and the conductor at T2
(local, free). Nothing reaches the paid tier. The author is a parameter.
"""

import argparse
import json
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

from . import subject_selection as selection
from .delivery import EMAIL_DIR, log_path_for
from .subject_selection import MIN_SCORE
from .weekly_column import (
    DEFAULT_AUTHOR,
    DEFAULT_MAX_ATTEMPTS,
    UnverifiedColumn,
    build_evidence_pack,
    build_prompt,
    compose_verified,
    render_html,
)

KIND = "weekly-column"
SUBJECT_PREFIX = "The weekly column"
# A 4-6 paragraph column. Generous, so a cut-off reply is rare; the gate rejects one anyway.
COMPOSE_MAX_TOKENS = 1500


@dataclass
class Outcome:
    """What one run did. ``status`` is ``nothing | no-headlines | unverified | verified``."""

    status: str
    candidate: selection.Candidate | None = None
    pack: dict | None = None
    column: dict | None = None
    errors: list[str] = field(default_factory=list)
    paths: list[Path] = field(default_factory=list)

    @property
    def exit_code(self) -> int:
        return {"nothing": 0, "verified": 0, "no-headlines": 2, "unverified": 3}[self.status]


def _week_of(today: date) -> str:
    return f"{today:%B} {today.day}, {today.year}"


def _write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _log(email_dir: Path, status: str, today: date, **fields) -> None:
    """One run record. The draft path reads the newest one, so every outcome must write it."""
    record = {"timestamp": datetime.now(timezone.utc).isoformat(), "status": status,
              "today": today.isoformat(), **fields}
    log = log_path_for(KIND, email_dir.parent)
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def _pack(candidate: selection.Candidate, retrieve, relevance_for) -> dict:
    """The evidence pack, gated on the subject when a scorer factory is given."""
    relevance = relevance_for(candidate.position) if relevance_for else None
    return build_evidence_pack(candidate.position, retrieve=retrieve, query=candidate.query,
                               relevance=relevance)


def _selection_fields(candidate: selection.Candidate) -> dict:
    return {"headline": candidate.headline, "position_id": candidate.subject_id,
            "position_subject": candidate.subject, "score": round(candidate.score, 4)}


def run(
    headlines,
    positions: list[dict],
    *,
    embed,
    retrieve,
    generate,
    article_text,
    today: date,
    email_dir: Path = EMAIL_DIR,
    min_score: float = MIN_SCORE,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    author: str = DEFAULT_AUTHOR,
    relevance_for=None,
) -> Outcome:
    """One weekly run. Only ``verified`` writes an email; every outcome logs one record. See
    the module docstring for what each outcome leaves on disk."""
    email_dir = Path(email_dir)
    headlines = list(headlines)
    if not headlines:
        _log(email_dir, "no-headlines", today)
        return Outcome("no-headlines")
    candidate = selection.select(headlines, positions, embed=embed, today=today,
                                 min_score=min_score)
    if candidate is None:
        _log(email_dir, "nothing", today, num_headlines=len(headlines))
        return Outcome("nothing")

    pack = _pack(candidate, retrieve, relevance_for)
    gate = {"dropped_passages": len(pack["relevance"]["dropped"])} if "relevance" in pack else {}
    stamp = today.isoformat()
    try:
        column = compose_verified(pack, generate=generate, article_text=article_text,
                                  max_attempts=max_attempts, author=author)
    except UnverifiedColumn as exc:
        email_dir.mkdir(parents=True, exist_ok=True)
        failed = email_dir / f"failed_weekly_column_{stamp}.json"
        _write_json(failed, {
            "status": "unverified", "today": stamp, "selection": candidate.to_json(),
            "attempts": exc.attempts, "errors": exc.errors, "rejected_draft": exc.column,
            "pack": pack,
        })
        _log(email_dir, "unverified", today, **_selection_fields(candidate),
             attempts=exc.attempts, errors=len(exc.errors), failed_file=str(failed), **gate)
        return Outcome("unverified", candidate, pack, exc.column, exc.errors, [failed])

    # Render before writing anything: a render error leaves no half-written email behind.
    html_body = render_html(column, pack, author=author, week_of=_week_of(today))
    title = column.get("title") or pack["subject"]
    subject_line = f"{SUBJECT_PREFIX} — {title}"

    email_dir.mkdir(parents=True, exist_ok=True)
    html_path = email_dir / f"weekly_column_{stamp}.html"
    json_path = email_dir / f"weekly_column_{stamp}.json"
    html_path.write_text(html_body, encoding="utf-8")
    _write_json(json_path, {
        "status": "verified", "today": stamp, "subject": subject_line, "author": author,
        "selection": candidate.to_json(), "column": column, "pack": pack,
    })
    # The record goes last: it is what makes the email draftable, so it must not name a file
    # that was never fully written.
    _log(email_dir, "verified", today, subject=subject_line, **_selection_fields(candidate),
         attempts=column["attempts"], warnings=len(column.get("warnings") or []),
         email_file=str(html_path), **gate)
    return Outcome("verified", candidate, pack, column, [], [html_path, json_path])


# ---------------------------------------------------------------------------
# Live seams (each replaced in tests at this boundary)
# ---------------------------------------------------------------------------


def _lazy(factory):
    """Build a seam on its first call. A quiet week never retrieves or composes, so it must
    not fail because the embeddings export is missing or the conductor is down."""
    built = []

    def call(*args):
        if not built:
            built.append(factory())
        return built[0](*args)

    return call


def _live_headlines() -> list[dict]:
    return selection._live_headlines()


def _live_embed(texts: list[str]):
    return selection._live_embed(texts)


def _live_retrieve():
    from .rag_eval import _live_retrieve as retrieve

    return retrieve()


def _live_relevance():
    """``position -> scorer`` over the sbert article index on disk. No conductor call."""
    from .pack_relevance import load_index, subject_relevance

    vectors, slugs = load_index()
    return lambda position: subject_relevance(position, vectors, slugs)


def _live_generate():
    """The conductor at T2. ``sources`` declare provenance, as every corpus caller must."""
    from .predictions import _call, _get_client
    from .utils import provenance_for_slugs

    client = _get_client()

    def generate(prompt: str, sources: list[dict]) -> str:
        return _call(client, prompt, max_tokens=COMPOSE_MAX_TOKENS, tier=2,
                     sources=provenance_for_slugs(s.get("slug", "") for s in sources))

    return generate


def _live_article_text():
    """Raw article bodies by slug: the text a quoted span must appear in verbatim."""
    from .utils import load_articles

    bodies = {a.get("slug", ""): a.get("body") or "" for a in load_articles()}
    return lambda slug: bodies.get(slug, "")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _dry_run(headlines, positions, *, embed, retrieve, today, min_score, author,
             relevance_for=None) -> int:
    """Selection and the prompt that would be sent. Never composes, never writes."""
    ranked = selection.rank(headlines, positions, embed=embed, today=today)
    chosen = selection._choose(ranked, min_score)
    print(selection.render(ranked, chosen))
    if chosen is None:
        return 0
    pack = _pack(chosen, retrieve, relevance_for)
    for hit in (pack.get("relevance") or {}).get("dropped", []):
        print(f"dropped off-subject: {hit['slug']} ({hit['score']})")
    print("\n--- prompt (dry run: not sent) ---\n")
    print(build_prompt(pack, author=author))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Write this week's column: select, compose, verify, render (roadmap #45).")
    parser.add_argument("--headlines", type=Path,
                        help="Headlines file (.json list, or text one per line). Default: the "
                             "live feeds, or the committed sample with --offline.")
    parser.add_argument("--positions", type=Path, default=selection.POSITIONS_PATH)
    parser.add_argument("--today", type=date.fromisoformat, default=None,
                        help="Run as of this date (YYYY-MM-DD; default today).")
    parser.add_argument("--min-score", type=float, default=MIN_SCORE)
    parser.add_argument("--max-attempts", type=int, default=DEFAULT_MAX_ATTEMPTS)
    parser.add_argument("--author", default=DEFAULT_AUTHOR)
    parser.add_argument("--email-dir", type=Path, default=EMAIL_DIR)
    parser.add_argument("--dry-run", action="store_true",
                        help="Select and print the prompt; never compose or write.")
    parser.add_argument("--offline", action="store_true",
                        help="Dry run with no network and no conductor: lexical embedder, "
                             "no retrieval (scores are not on the calibrated scale).")
    args = parser.parse_args(argv)

    if args.headlines:
        headlines = selection.load_headlines(args.headlines)
    elif args.offline:
        headlines = selection.load_headlines(selection.SAMPLE_HEADLINES)
    else:
        headlines = _live_headlines()
    no_headlines = ("no headlines: the feeds returned nothing (network down?) or the file "
                    "is empty")
    if not headlines and (args.offline or args.dry_run):
        print(no_headlines, file=sys.stderr)
        return 2
    try:
        positions = selection.load_positions(args.positions)
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 2
    today = args.today or date.today()

    if args.offline:
        return _dry_run(headlines, positions, embed=selection.lexical_embed,
                        retrieve=lambda query, top_k: [], today=today,
                        min_score=args.min_score, author=args.author)
    if args.dry_run:
        return _dry_run(headlines, positions, embed=_live_embed, retrieve=_live_retrieve(),
                        today=today, min_score=args.min_score, author=args.author,
                        relevance_for=_lazy(_live_relevance))

    outcome = run(headlines, positions, embed=_live_embed, retrieve=_lazy(_live_retrieve),
                  generate=_lazy(_live_generate), article_text=_lazy(_live_article_text),
                  today=today, email_dir=args.email_dir, min_score=args.min_score,
                  max_attempts=args.max_attempts, author=args.author,
                  relevance_for=_lazy(_live_relevance))
    if outcome.status == "no-headlines":
        print(no_headlines, file=sys.stderr)
    elif outcome.status == "nothing":
        print("nothing this week: no subject cleared the bar; no column written")
    elif outcome.status == "unverified":
        print(f"UNVERIFIED: no draft passed the citation gate; nothing rendered or drafted. "
              f"See {outcome.paths[0]}", file=sys.stderr)
        for error in outcome.errors:
            print(f"  - {error}", file=sys.stderr)
    else:
        c = outcome.candidate
        print(f"verified: {c.subject_id} for {c.headline!r} in {outcome.column['attempts']} "
              f"draft(s)")
        for path in outcome.paths:
            print(f"  wrote {path}")
        print("  next: make send-weekly-column (dry run), then the Gmail MCP draft")
    return outcome.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
