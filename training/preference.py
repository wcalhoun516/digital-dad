"""Synthetic preference pairs: his passage vs a bland rewrite of it (roadmap #55).

ADR D19 found that instruction-pair LoRA on ~453K tokens learns surface markers: hinge
vocabulary up 3.5x and lexical variety down two-thirds. A preference objective (DPO/ORPO) asks a
different question. Given the same prompt, prefer *his* continuation over a version that says
the same things blandly. It is the one technique D19 lists that manufactures new signal from
the corpus already in hand.

A pair isolates voice from content only if the two sides differ in voice alone:

- **Same content.** ``rejected`` is a rewrite of ``chosen`` itself, told to keep every fact,
  figure, name and claim in order. A rewrite that drops most of the figures says something
  else, so it is refused (``figures``).
- **Same length.** DPO's best-known bias is length. A rejected side that is systematically
  shorter teaches "longer is better", and the probe on 2026-12-22 showed the local model
  writes 0.55–0.8 of the original's words. Each reply must sit in a word-ratio band, and one
  retry tells the model both counts. The preflight also refuses a set whose *mean* ratio
  drifts.
- **Not a copy.** A rewrite that reuses most of his phrasing is no contrast (``copy``).

The prompt is ``prepare``'s continue-passage shape (his opening sentence in the user turn), with
no persona, so nothing here names the subject. The split is the instruction set's own, via
``dapt.load_split_bodies``: three objectives, the same tokens, and the same held-out articles.

Rewrites come from the conductor's tier 1 (cheap rewrites; free and local). They are cached by
prompt version and passage in ``CACHE_PATH``, so a rerun costs nothing and ``--limit`` builds
the set across several nights. The filter runs at build time against the cached reply, so
retuning it needs no new calls. Run ``make training`` first, then ``make preference-prep``.
"""

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

from analysis.conductor import CONDUCTOR_BASE_URL, require_conductor
from training.dapt import _squash, load_split_bodies
from training.finetune_config import FINETUNE_DIR, _refusal_message, write_jsonl
from training.finetune_preflight import PreflightError
from training.prepare import (
    _CONTINUE_TEMPLATE,
    DATA_DIR,
    EVAL_QUESTIONS_PATH,
    TRAINING_DIR,
    _article_to_topic,
    _split_lead,
    chunk_body,
)

__all__ = ["PreflightError"]

PREFERENCE_DIR = FINETUNE_DIR / "preference"
# Outside PREFERENCE_DIR: a trainer's --data dir must hold only the pair files.
CACHE_PATH = FINETUNE_DIR / "preference_rewrites.jsonl"

# A passage is short enough for a small model to rewrite whole and faithfully, and long enough
# for his voice to show.
PAIR_MAX_CHARS = 1200
PAIR_MIN_WORDS = 40

# Per-pair word ratio (rejected / chosen), and the band the whole set's mean must sit in.
LENGTH_BAND = (0.75, 1.33)
MEAN_LENGTH_BAND = (0.9, 1.1)
COPY_SHINGLE_WORDS = 6
COPY_MAX_SHARE = 0.5  # of the rewrite's 6-grams that may be his verbatim
FIGURES_MAX_MISSING = 0.5  # of his figures a rewrite may spell out or lose

REWRITE_VERSION = 1  # bump when REWRITE_PROMPT changes: the cache keys on it
REWRITE_PROMPT = """Rewrite the passage below in plain, neutral, generic prose, the way a cautious textbook or a press release would put it.

Keep every fact, figure, name and claim, in the same order. Remove the personality: no rhetorical questions, no irony or humour, no vivid metaphors, no first person, no distinctive turns of phrase.
Keep the same length: about {words} words.
Reply with the rewritten passage only: no title, no introduction, no notes.

Passage:
{passage}"""
RETRY_NOTE = (
    "Your previous rewrite was {got} words; the passage is {words} words. "
    "Rewrite it again at about {words} words.\n\n"
)


def _words(text: str) -> int:
    return len((text or "").split())


# --- passages -----------------------------------------------------------------------------


def _lead_and_rest(passage: str) -> tuple[str, str]:
    """Opening sentence and remainder; failing a sentence break, the first paragraph."""
    lead, rest = _split_lead(passage)
    if not rest and "\n\n" in passage:
        lead, rest = (part.strip() for part in passage.split("\n\n", 1))
    return lead, rest


def passages_for(
    title: str, body: str, max_chars: int = PAIR_MAX_CHARS, min_words: int = PAIR_MIN_WORDS
) -> list[dict]:
    """One article body → ``{"prompt", "chosen"}`` stubs, one per passage worth pairing."""
    topic = _article_to_topic(title)
    out = []
    for passage in chunk_body(body, max_chars):
        lead, rest = _lead_and_rest(passage)
        if _words(rest) >= min_words:
            out.append(
                {"prompt": _CONTINUE_TEMPLATE.format(topic=topic, lead=lead), "chosen": rest}
            )
    return out


# --- reply cleaning and the filter ---------------------------------------------------------

_PREAMBLE = re.compile(r"^(sure|certainly|okay|ok|here(?: is|'s| are)|rewritten|rewrite)\b", re.I)
_HEADING = re.compile(r"^\s*(#{1,6}\s+\S.*|\*\*[^*]+\*\*)\s*$")  # a title it was told not to add
_QUOTES = {'"': '"', "“": "”", "'": "'"}


def clean_reply(reply: str) -> str:
    """The rewritten prose alone, without a preamble, fences, wrapping quotes or notes."""
    lines = [ln for ln in (reply or "").strip().splitlines() if not ln.strip().startswith("```")]
    while lines and (
        not lines[0].strip()
        or (
            len(lines[0]) < 100
            and (
                lines[0].rstrip().endswith(":")
                or _PREAMBLE.match(lines[0])
                or _HEADING.match(lines[0])
            )
        )
    ):
        lines.pop(0)
    paras = [p.strip() for p in re.split(r"\n\s*\n", "\n".join(lines)) if p.strip()]
    while len(paras) > 1 and re.match(r"^\(?note\b", paras[-1], re.I):
        paras.pop()
    text = "\n\n".join(paras).strip()
    if len(text) > 1 and _QUOTES.get(text[0]) == text[-1]:
        text = text[1:-1].strip()
    return text


_FIGURE = re.compile(r"(?<![A-Za-z0-9.,])\d[\d,]*(?:\.\d+)?")


def figures(text: str) -> set[str]:
    """The standalone numbers in ``text``, commas dropped: never digits inside a word."""
    return {m.group().replace(",", "").rstrip(".") for m in _FIGURE.finditer(text or "")} - {""}


def _shingles(text: str, n: int = COPY_SHINGLE_WORDS) -> list[str]:
    words = re.findall(r"[a-z0-9']+", (text or "").lower())
    return [" ".join(words[i : i + n]) for i in range(len(words) - n + 1)]


def reject_reason(chosen: str, rejected: str) -> str | None:
    """Why ``rejected`` is no clean contrast for ``chosen`` (``None`` if it is)."""
    if not (rejected or "").strip():
        return "empty"
    ratio = _words(rejected) / max(_words(chosen), 1)
    if not LENGTH_BAND[0] <= ratio <= LENGTH_BAND[1]:
        return "length"
    theirs, his = _shingles(rejected), set(_shingles(chosen))
    if theirs and sum(s in his for s in theirs) / len(theirs) > COPY_MAX_SHARE:
        return "copy"
    wanted = figures(chosen)
    if wanted and len(wanted - figures(rejected)) / len(wanted) > FIGURES_MAX_MISSING:
        return "figures"
    return None


def rewrite(chosen: str, chat) -> dict:
    """Ask ``chat`` for a bland rewrite; a reply of the wrong length gets one retry."""
    words = _words(chosen)
    prompt = REWRITE_PROMPT.format(words=words, passage=chosen)
    reply, model = chat(prompt)
    text, attempts = clean_reply(reply), 1
    reason = reject_reason(chosen, text)
    if reason == "length":
        note = RETRY_NOTE.format(got=_words(text), words=words)
        reply, model = chat(note + prompt)
        text, attempts = clean_reply(reply), 2
        reason = reject_reason(chosen, text)
    return {"rejected": text, "reason": reason, "model": model, "attempts": attempts}


def conductor_chat(prompt: str) -> tuple[str, str]:
    """Tier 1 through the conductor: returns ``(reply, model that served it)``."""
    from openai import OpenAI

    response = OpenAI(base_url=CONDUCTOR_BASE_URL, api_key="local").chat.completions.create(
        model="auto",
        max_tokens=1200,
        messages=[{"role": "user", "content": prompt}],
        extra_body={"tier": 1, "function": "text"},
    )
    return response.choices[0].message.content or "", getattr(response, "model", "") or ""


# --- cache --------------------------------------------------------------------------------


class RewriteCache:
    """Append-only JSONL of rewrites, keyed by prompt version and passage text."""

    def __init__(self, path):
        self.path = Path(path)
        self._entries: dict[str, dict] = {}
        if self.path.exists():
            for line in self.path.read_text().splitlines():
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue  # a line torn by a killed run
                self._entries[entry.pop("key")] = entry

    @staticmethod
    def _key(chosen: str) -> str:
        return hashlib.sha256(f"{REWRITE_VERSION}\n{chosen}".encode()).hexdigest()

    def get(self, chosen: str) -> dict | None:
        return self._entries.get(self._key(chosen))

    def put(self, chosen: str, entry: dict) -> None:
        key = self._key(chosen)
        self._entries[key] = dict(entry)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a") as f:
            f.write(json.dumps({"key": key, **entry}) + "\n")


# --- building pairs ------------------------------------------------------------------------


def build_pairs(split: dict, chat, cache: RewriteCache, limit: int | None = None) -> dict:
    """Pair every passage on its article's side of the split.

    Passages are visited in a stable hash order, so ``limit`` (a cap on *new* calls) samples
    the whole corpus, both sides included, rather than the first articles. ``chat=None`` is a
    dry run that uses only the cache.
    """
    stubs = []
    for side, slugs in (("train", split["train_slugs"]), ("valid", split["valid_slugs"])):
        for slug in slugs:
            for i, stub in enumerate(
                passages_for(split["titles"].get(slug, ""), split["bodies"][slug])
            ):
                order = hashlib.sha1(f"{slug}\0{i}".encode()).hexdigest()
                stubs.append((order, side, stub))
    stubs.sort(key=lambda t: t[0])

    out: dict = {"train": [], "valid": [], "n_passages": len(stubs)}
    n_called = n_cached = n_uncached = 0
    rejections: Counter = Counter()
    models: Counter = Counter()
    for _, side, stub in stubs:
        entry = cache.get(stub["chosen"])
        if entry is not None:
            n_cached += 1
        elif chat is not None and (limit is None or n_called < limit):
            entry = rewrite(stub["chosen"], chat)
            cache.put(stub["chosen"], entry)
            n_called += 1
        else:
            n_uncached += 1
            continue
        models[entry.get("model") or "?"] += 1
        rejected = clean_reply(entry["rejected"])  # a cleaner fix reaches old entries too
        reason = reject_reason(stub["chosen"], rejected)
        if reason:
            rejections[reason] += 1
        else:
            out[side].append({**stub, "rejected": rejected})
    out.update(
        n_called=n_called,
        n_cached=n_cached,
        n_uncached=n_uncached,
        rejections=dict(rejections),
        models=dict(models),
    )
    return out


# --- preflight ----------------------------------------------------------------------------


def preference_preflight(train: list[dict], valid: list[dict]) -> dict:
    """Every check a pair set must pass before a trainer sees it."""
    pairs = train + valid
    malformed = [
        i
        for i, r in enumerate(pairs)
        if set(r) != {"prompt", "chosen", "rejected"}
        or not all(isinstance(r[k], str) and r[k].strip() for k in r)
        or _squash(r["chosen"]) == _squash(r["rejected"])
    ]
    digest = lambda r: hashlib.sha1(_squash(r.get("chosen")).encode()).hexdigest()  # noqa: E731
    overlap = {digest(r) for r in train} & {digest(r) for r in valid}
    ratios = [_words(r.get("rejected")) / max(_words(r.get("chosen")), 1) for r in pairs]
    mean = sum(ratios) / len(ratios) if ratios else 1.0
    checks = {
        "pair_shape": {"ok": not malformed, "n": len(pairs), "n_malformed": len(malformed)},
        "split_disjoint": {"ok": not overlap, "n_overlap": len(overlap)},
        "length_balance": {
            "ok": MEAN_LENGTH_BAND[0] <= mean <= MEAN_LENGTH_BAND[1],
            "mean_ratio": round(mean, 3),
        },
        "both_sides": {"ok": bool(train) and bool(valid)},
    }
    return {
        "n_train": len(train),
        "n_valid": len(valid),
        "checks": checks,
        "ok": all(c["ok"] for c in checks.values()),
    }


def render_preference_report(report: dict) -> str:
    c = report["checks"]
    mark = lambda check: "PASS" if check["ok"] else "FAIL"  # noqa: E731
    shape, disj, length = c["pair_shape"], c["split_disjoint"], c["length_balance"]
    lo, hi = MEAN_LENGTH_BAND
    return "\n".join(
        [
            f"Preference preflight — {'PASS' if report['ok'] else 'FAIL'}",
            f"  split: train={report['n_train']}  valid={report['n_valid']} pairs",
            "",
            f"  [{mark(shape)}] pair shape: {shape['n'] - shape['n_malformed']}/{shape['n']} "
            "prompt/chosen/rejected, chosen ≠ rejected",
            f"  [{mark(disj)}] split disjoint: {disj['n_overlap']} passage(s) on both sides",
            f"  [{mark(length)}] length balance: mean rejected/chosen words "
            f"{length['mean_ratio']} (must be {lo}–{hi}: DPO learns length otherwise)",
            f"  [{mark(c['both_sides'])}] both sides: a pair set needs train and valid pairs",
        ]
    )


def render_build_summary(built: dict) -> str:
    rej = ", ".join(f"{k} {v}" for k, v in sorted(built["rejections"].items())) or "none"
    models = ", ".join(f"{k} {v}" for k, v in sorted(built["models"].items())) or "none"
    return (
        f"passages: {built['n_passages']}  rewritten now: {built['n_called']}  "
        f"from cache: {built['n_cached']}  not yet rewritten: {built['n_uncached']}\n"
        f"refused: {rej}\nmodels: {models}"
    )


# --- staging ------------------------------------------------------------------------------


def stage_preference_data(
    training_dir=TRAINING_DIR,
    data_dir=DATA_DIR,
    questions_path=EVAL_QUESTIONS_PATH,
    out_dir=PREFERENCE_DIR,
    cache_path=CACHE_PATH,
    chat=None,
    limit: int | None = None,
    force: bool = False,
) -> dict:
    """Write ``train.jsonl`` / ``valid.jsonl`` pairs into ``out_dir``.

    The ``dapt`` contract: a set that fails any check raises ``PreflightError`` and **nothing
    is written** (the rewrite cache keeps what was paid for). ``force=True`` overrides it.
    """
    out_dir = Path(out_dir)
    split = load_split_bodies(training_dir, data_dir, questions_path)
    built = build_pairs(split, chat, RewriteCache(cache_path), limit)
    report = preference_preflight(built["train"], built["valid"])
    if not report["ok"] and not force:
        raise PreflightError(
            _refusal_message(
                render_build_summary(built) + "\n" + render_preference_report(report), out_dir
            )
        )
    out_dir.mkdir(parents=True, exist_ok=True)
    write_jsonl(out_dir / "train.jsonl", built["train"])
    write_jsonl(out_dir / "valid.jsonl", built["valid"])
    return {
        "n_train": len(built["train"]),
        "n_valid": len(built["valid"]),
        "preflight_ok": report["ok"],
        "report": report,
        "built": built,
    }


def run(argv=None) -> int:
    """CLI: rewrite, filter, preflight and stage the pairs. Returns an exit code."""
    parser = argparse.ArgumentParser(description="Stage synthetic preference pairs (roadmap #55).")
    parser.add_argument("--training-dir", default=str(TRAINING_DIR), help="`make training` output")
    parser.add_argument("--out-dir", default=str(PREFERENCE_DIR), help="trainer --data dir")
    parser.add_argument("--cache", default=str(CACHE_PATH), help="rewrite cache (JSONL)")
    parser.add_argument("--limit", type=int, default=None, help="at most N new rewrites")
    parser.add_argument("--dry-run", action="store_true", help="count passages; call nothing")
    parser.add_argument("--force", action="store_true", help="stage even if the preflight fails")
    args = parser.parse_args(argv)

    if args.dry_run:
        try:
            split = load_split_bodies(args.training_dir)
        except FileNotFoundError as e:
            print(e)
            return 1
        print(render_build_summary(build_pairs(split, None, RewriteCache(args.cache))))
        return 0
    if not require_conductor(extra="Preference pairs need tier 1 for the rewrites."):
        return 2
    try:
        counts = stage_preference_data(
            args.training_dir,
            out_dir=args.out_dir,
            cache_path=args.cache,
            chat=conductor_chat,
            limit=args.limit,
            force=args.force,
        )
    except (FileNotFoundError, PreflightError) as e:
        print(e)
        return 1
    print(render_build_summary(counts["built"]))
    print(render_preference_report(counts["report"]))
    if not counts["preflight_ok"]:
        print("\nWARNING: --force staged a set the preflight rejected.")
    print(
        f"\nStaged {counts['n_train']} train / {counts['n_valid']} valid pairs in {args.out_dir}."
    )
    return 0


if __name__ == "__main__":
    sys.exit(run())
