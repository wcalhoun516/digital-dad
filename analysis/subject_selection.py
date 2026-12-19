"""Subject selection for the weekly column (roadmap #44): this week's news x his positions.

The column writes about current events in his voice and closes with his adjudicated record on
the subject, so the subject has to be one he wrote about **deeply**, whose record is **known**,
and that **this week's news is actually about**. Each (headline, subject) pair is scored

    score = match x depth x coverage x recency            (each factor in [0, 1])

- **match**: the best cosine between the headline and the subject's name (with aliases) or
  any one of its claims, clipped at 0, after **centring** every vector on the mean of all his
  claims. Both choices were measured on 2026-12-19 against 36 real headlines. On raw cosine
  the deepest subjects are hubs: ``fed-policy`` scored 0.44-0.55 against everything, a James
  Bond game included, because every vector of economics prose leans the same way. A blended
  subject vector (name + mean claim, as ``positions`` clusters with) is a centroid and makes
  that worse. Centred, the same subjects score 0.11-0.20 on unrelated headlines and 0.45-0.50
  on Fed ones, and "China fends off another push to curb its cheap exports" goes to
  ``china-economy`` (0.52), not the deepest subject.
- **depth**: ``n / (n + DEPTH_HALF)`` over the subject's claim count. One claim is a remark,
  thirty are a position.
- **coverage**: the share of claims with a settled verdict (vindicated, wrong, mixed),
  smoothed as ``(settled + 1) / (n + 2)``. The column's closing record needs settled claims,
  but an all-pending subject is thin, not impossible, so it is never zeroed.
- **recency**: ``0.5 ** (years since his latest claim / RECENCY_HALF_LIFE_YEARS)``.

Each subject keeps its best headline. The highest score wins, ties going to the lower subject
id, so a given input always gives the same answer. Below ``MIN_SCORE`` the answer is
``None``: **nothing this week** is a normal outcome, not an error. A forced column on a weak
match is the failure this guards against.

Headlines come from ``on_this_day._fetch_headlines`` (the configured feeds), or from a file.
The embedder is an injected seam. Live, it is the pinned ``sbert-mpnet-v2`` via the conductor
(embeddings only, no LLM, no paid tier). ``--offline`` swaps in ``lexical_embed``, a
bag-of-words stand-in that needs no conductor. It is good enough for a smoke run, but its
scores are on a different scale from the calibrated ``MIN_SCORE``.

Nothing here names an author: any ``positions.json`` and any headline source work.
"""

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Callable, Iterable, Sequence

import numpy as np

from .utils import DATA_DIR

POSITIONS_PATH = DATA_DIR / "analysis" / "positions.json"
# Committed, public headlines (the On This Day matches from 2026-10-04 to 2026-12-13) for
# `--offline` smoke runs and calibration.
SAMPLE_HEADLINES = Path(__file__).resolve().parent.parent / "eval" / "headlines_sample.txt"

SETTLED = frozenset({"vindicated", "wrong", "mixed"})
# Claim count at which depth is 0.5.
DEPTH_HALF = 5
RECENCY_HALF_LIFE_YEARS = 3.0
# Calibrated 2026-12-19 with sbert-mpnet-v2 over the committed positions.json (107 subjects):
# the 11 headlines in eval/headlines_sample.txt plus 23 distinct live feed headlines, each
# labelled by hand as on his ground or not. Every off-topic headline (games, films, cyclists,
# Theranos, cyber-attacks) scored <= 0.128. All 6 headlines at >= 0.20 got the right subject
# (Fed x2, inflation, China exports, Japan's rate hikes); between 0.15 and 0.20 the subject
# starts to be wrong ("Stocks rally" -> inflation at 0.175). Precision first, as with
# on_this_day.ROUNDUP_THRESHOLD: a missed week costs nothing, a forced column costs trust.
# Re-measure when the embedder, the positions threshold or a factor's shape changes.
MIN_SCORE = 0.20

Embed = Callable[[list[str]], Sequence[Sequence[float]]]


@dataclass(frozen=True)
class Candidate:
    """One subject paired with its best headline this week, and why it scored what it did."""

    subject_id: str
    subject: str
    headline: str
    source: str
    match: float
    depth: float
    coverage: float
    recency: float
    position: dict

    @property
    def score(self) -> float:
        return self.match * self.depth * self.coverage * self.recency

    @property
    def query(self) -> str:
        """The retrieval query for ``weekly_column.build_evidence_pack``: this week's news."""
        return self.headline

    def breakdown(self) -> dict:
        return {"match": self.match, "depth": self.depth, "coverage": self.coverage,
                "recency": self.recency, "score": self.score}

    def to_json(self) -> dict:
        return {"subject_id": self.subject_id, "subject": self.subject,
                "headline": self.headline, "source": self.source, "query": self.query,
                "breakdown": self.breakdown()}


# ---------------------------------------------------------------------------
# Factors
# ---------------------------------------------------------------------------


def depth_factor(num_claims: int) -> float:
    return num_claims / (num_claims + DEPTH_HALF) if num_claims > 0 else 0.0


def coverage_factor(claims: list[dict]) -> float:
    settled = sum(1 for c in claims if c.get("verdict") in SETTLED)
    return (settled + 1) / (len(claims) + 2)


def recency_factor(latest: str | None, today: date) -> float:
    try:
        then = date.fromisoformat((latest or "")[:10])
    except ValueError:
        return 0.0
    years = max(0.0, (today - then).days / 365.25)
    return 0.5 ** (years / RECENCY_HALF_LIFE_YEARS)


def _latest(position: dict) -> str | None:
    span = position.get("span") or [None, None]
    if span[-1]:
        return span[-1]
    dates = [c.get("date") for c in position.get("claims", []) if c.get("date")]
    return max(dates) if dates else None


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------


def _unit(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return matrix / np.where(norms == 0, 1.0, norms)


def _normalize_headlines(headlines: Iterable) -> list[dict]:
    out = []
    for h in headlines:
        if isinstance(h, dict):
            title, source = (h.get("title") or "").strip(), h.get("source", "")
        else:
            title, source = str(h).strip(), ""
        if title:
            out.append({"title": title, "source": source})
    return out


def _subject_text(position: dict) -> str:
    names = [position["subject"], *[a for a in position.get("aliases", [])
                                    if a != position["subject"]]]
    return "; ".join(names)


def rank(headlines: Iterable, positions: list[dict], *, embed: Embed,
         today: date) -> list[Candidate]:
    """Every subject with claims, paired with its best headline, best score first."""
    heads = _normalize_headlines(headlines)
    subjects = [p for p in positions if p.get("claims")]
    if not heads or not subjects:
        return []

    claim_texts = [f"{p['subject']}: {c.get('claim', '')}" for p in subjects for c in p["claims"]]
    texts = [h["title"] for h in heads] + [_subject_text(p) for p in subjects] + claim_texts
    vectors = np.asarray(embed(texts), dtype=float)  # one call: the conductor batches it
    head_vecs = _unit(vectors[: len(heads)])
    own_vecs = _unit(vectors[len(heads): len(heads) + len(subjects)])
    claim_vecs = _unit(vectors[len(heads) + len(subjects):])

    # Centre on what his writing has in common (the mean claim), so "is economics prose" is
    # not counted as a match. With one subject there is nothing to contrast with.
    if len(subjects) > 1:
        centre = claim_vecs.mean(axis=0)
        head_vecs = _unit(head_vecs - centre)
        own_vecs = _unit(own_vecs - centre)
        claim_vecs = _unit(claim_vecs - centre)

    head_by_claim = head_vecs @ claim_vecs.T  # headlines x all claims
    head_by_own = head_vecs @ own_vecs.T  # headlines x subjects
    sims = np.empty((len(heads), len(subjects)))
    start = 0
    for j, p in enumerate(subjects):
        n = len(p["claims"])
        # A subject matches on its name or its single most relevant claim, not their average.
        sims[:, j] = np.maximum(head_by_own[:, j], head_by_claim[:, start: start + n].max(axis=1))
        start += n

    candidates = []
    for j, p in enumerate(subjects):
        i = int(np.argmax(sims[:, j]))  # first headline wins a tie: stable for a given input
        candidates.append(Candidate(
            subject_id=p["id"], subject=p["subject"], headline=heads[i]["title"],
            source=heads[i]["source"], match=min(1.0, max(0.0, float(sims[i, j]))),
            depth=depth_factor(len(p["claims"])), coverage=coverage_factor(p["claims"]),
            recency=recency_factor(_latest(p), today), position=p,
        ))
    candidates.sort(key=lambda c: (-c.score, c.subject_id))
    return candidates


def select(headlines: Iterable, positions: list[dict], *, embed: Embed, today: date,
           min_score: float = MIN_SCORE) -> Candidate | None:
    """This week's subject, or ``None`` for nothing this week."""
    return _choose(rank(headlines, positions, embed=embed, today=today), min_score)


def _choose(ranked: list[Candidate], min_score: float) -> Candidate | None:
    if ranked and ranked[0].score > 0 and ranked[0].score >= min_score:
        return ranked[0]
    return None


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------


def load_headlines(path: Path) -> list[dict]:
    """A ``.json`` list of strings or ``{title, source}`` objects, or text, one per line
    (blank lines skipped, and ``# ...`` comment lines: a headline like ``#1 Fed ...`` is kept)."""
    path = Path(path)
    raw = path.read_text(encoding="utf-8")
    if path.suffix.casefold() == ".json":
        items = json.loads(raw)
        if not isinstance(items, list):
            raise ValueError(f"{path}: expected a JSON list of headlines, got "
                             f"{type(items).__name__}")
    else:
        items = [line for line in raw.splitlines() if not _is_comment(line)]
    out = []
    for item in _normalize_headlines(items):
        out.append({"title": item["title"], "source": item["source"] or str(path)})
    return out


def _is_comment(line: str) -> bool:
    stripped = line.strip()
    return stripped == "#" or stripped.startswith("# ")


def load_positions(path: Path = POSITIONS_PATH) -> list[dict]:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"No positions at {path}. Run `make positions` first.")
    return json.loads(path.read_text(encoding="utf-8"))["subjects"]


_WORD = re.compile(r"[a-z0-9]+")
_STOP = frozenset("the and for with from that this are was its his her how why what will "
                  "into over than has have not but you your our their about after".split())


def lexical_embed(texts: list[str], dims: int = 1024) -> list[list[float]]:
    """Hashed bag of words: an offline stand-in for the live embedder (smoke runs only)."""
    out = []
    for text in texts:
        vec = [0.0] * dims
        for word in _WORD.findall(text.casefold()):
            if len(word) > 2 and word not in _STOP:
                vec[int(hashlib.md5(word.encode()).hexdigest(), 16) % dims] += 1.0
        out.append(vec)
    return out


def _live_embed(texts: list[str]) -> list[list[float]]:
    from .positions import _live_embed as embed

    return embed(texts)


def _live_headlines() -> list[dict]:
    from .on_this_day import _fetch_headlines

    return _fetch_headlines()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def render(ranked: list[Candidate], chosen: Candidate | None, top: int = 5) -> str:
    lines = [f"{'score':>6}  {'match':>5} {'depth':>5} {'cover':>5} {'recent':>6}  "
             f"{'subject':<28}  headline"]
    for c in ranked[:top]:
        lines.append(f"{c.score:6.3f}  {c.match:5.2f} {c.depth:5.2f} {c.coverage:5.2f} "
                     f"{c.recency:6.2f}  {c.subject_id:<28.28}  {c.headline}")
    lines.append("")
    if chosen is None:
        lines.append("nothing this week")
    else:
        lines.append(f"selected: {chosen.subject_id} ({chosen.subject}) for {chosen.headline!r}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Pick this week's column subject from headlines x positions (roadmap #44)."
    )
    parser.add_argument("--headlines", type=Path,
                        help="Headlines file (.json list, or text one per line). Default: the "
                             "live feeds, or the committed sample with --offline.")
    parser.add_argument("--positions", type=Path, default=POSITIONS_PATH)
    parser.add_argument("--offline", action="store_true",
                        help="No network, no conductor: lexical embedder (scores are not on "
                             "the calibrated scale).")
    parser.add_argument("--today", type=date.fromisoformat, default=None,
                        help="Score recency as of this date (YYYY-MM-DD; default today).")
    parser.add_argument("--min-score", type=float, default=MIN_SCORE)
    parser.add_argument("--top", type=int, default=5)
    parser.add_argument("--json", action="store_true", help="Print JSON instead of a table.")
    args = parser.parse_args(argv)

    if args.headlines:
        headlines = load_headlines(args.headlines)
    elif args.offline:
        headlines = load_headlines(SAMPLE_HEADLINES)
    else:
        headlines = _live_headlines()
    if not headlines:
        # The feed fetcher swallows network errors and returns []. That is not a quiet week:
        # say so and fail, so a runner never skips the column because the feeds were down.
        print("no headlines: the feeds returned nothing (network down?) or the file is empty",
              file=sys.stderr)
        return 2
    embed = lexical_embed if args.offline else _live_embed
    today = args.today or date.today()

    ranked = rank(headlines, load_positions(args.positions), embed=embed, today=today)
    chosen = _choose(ranked, args.min_score)

    if args.json:
        print(json.dumps({"today": today.isoformat(), "min_score": args.min_score,
                          "num_headlines": len(headlines),
                          "selected": chosen.to_json() if chosen else None,
                          "ranked": [c.to_json() for c in ranked[: args.top]]}, indent=2))
    else:
        print(render(ranked, chosen, top=args.top))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
