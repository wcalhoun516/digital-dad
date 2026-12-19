"""The citation gate — the weekly column's publish gate (roadmap #46).

Sits between ``weekly_column.compose`` and ``weekly_column.render_html``. The approved spec's
rule is that an unverified column is never rendered or drafted. This module is the check that
makes the rule enforceable::

    compose ─► verify ─► render_html
                 │
                 └─ errors ─► compose(..., feedback=errors)   (weekly_column.compose_verified)

``verify(column, pack, *, article_text)`` returns a ``GateResult``. It **fails closed**: any
doubt is an error, never a pass. The rules:

1. The column has at least one non-blank paragraph.
2. Every ``[n]`` marker resolves to a source in the evidence pack.
3. Every paragraph carries at least one marker. The title is exempt.
4. Every quoted span (straight or curly double quotes, four or more words) appears verbatim
   in the text of an article its paragraph cites. A quote in the title may come from any
   source the column cites. Unbalanced quote marks are an error, since the span is unknowable.
   A span with an ellipsis must have every fragment in the same article.

A source the column never cites is a **warning**, not an error: the pack is a menu.

**Matching drops whitespace instead of collapsing it.** The raw corpus lost spaces where markup
was stripped (``caseagainstan``), so ``"the case against an"`` would never match a collapsed
body. ``normalize_for_match`` also applies NFKC, case-folds, unifies dashes, and drops quote
marks and apostrophes of every kind, since bodies carry inner quotes that a column quoting the
passage drops or nests. Dropping a character can join two words into a third, but only in a
way that keeps every letter in order. A quote that passes is still the author's characters in the author's order.

Article text comes through the injected ``article_text(slug) -> str`` seam, so the gate is
pure and its tests never read ``data/raw``. A seam that raises or returns nothing is an error
for any quote that needed it.
"""

import re
import unicodedata
from dataclasses import dataclass, field

MIN_QUOTE_WORDS = 4

_MARKER = re.compile(r"\[(\d+)\]")
_STRAIGHT_QUOTE = re.compile(r'"([^"]*)"')
_CURLY_QUOTE = re.compile("“([^“”]*)”")
_ELLIPSIS = re.compile(r"\.\s*\.\s*\.|…")
_WORD = re.compile(r"\w+")
_EDGE_PUNCT = " \t\n.,;:!?'\""

# Quote marks and apostrophes of every kind are dropped, like whitespace. The bodies carry
# inner quotes (against “phantom billing”) that a column quoting the passage drops or
# nests, and 5 of 60 real 8-word spans failed on them in the 2026-12-18 probe.
_QUOTE_MARKS = "'\"‘’‚‛′“”„‟″«»"
_DASHES = "‐‑‒–—―−"
_CHAR_MAP = str.maketrans({**dict.fromkeys(_QUOTE_MARKS, ""), **dict.fromkeys(_DASHES, "-")})
_WHITESPACE = re.compile(r"\s+")
_DASH_RUN = re.compile(r"-+")


def normalize_for_match(text: str) -> str:
    """Fold text to the form quotes are matched in: NFKC, no whitespace and no quote marks.

    Case-folded too, since a quote opening a sentence is often capitalised where the original
    was not. Runs of dashes become one, so ``--`` and an em-dash meet.
    """
    text = unicodedata.normalize("NFKC", text or "").translate(_CHAR_MAP).casefold()
    return _DASH_RUN.sub("-", _WHITESPACE.sub("", text))


@dataclass
class GateResult:
    """``errors`` block publication and read as ``compose(..., feedback=errors)`` input."""

    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _markers(text: str) -> list[int]:
    return [int(n) for n in _MARKER.findall(text)]


def _quotes(text: str) -> list[str] | None:
    """The quoted spans worth checking, or ``None`` when the quote marks don't balance."""
    if text.count('"') % 2 or text.count("“") != text.count("”"):
        return None
    spans = _STRAIGHT_QUOTE.findall(text) + _CURLY_QUOTE.findall(text)
    return [s for s in spans if len(_WORD.findall(_MARKER.sub(" ", s))) >= MIN_QUOTE_WORDS]


def _fragments(span: str) -> list[str]:
    parts = (normalize_for_match(p.strip(_EDGE_PUNCT)) for p in _ELLIPSIS.split(_MARKER.sub(" ", span)))
    return [p for p in parts if p]


class _Bodies:
    """Fetch each cited article's text once, recording every failure as an error."""

    def __init__(self, by_n: dict, article_text, errors: list[str]):
        self._by_n, self._fetch, self._errors = by_n, article_text, errors
        self._cache: dict[int, str | None] = {}

    def get(self, n: int) -> str | None:
        if n not in self._cache:
            slug = self._by_n[n].get("slug", "")
            try:
                body = normalize_for_match(self._fetch(slug))
            except Exception as exc:  # any seam failure is a doubt, and doubt fails closed
                body = ""
                reason = f"{type(exc).__name__}: {exc}"
            else:
                reason = "the text is empty"
            if not body:
                self._errors.append(
                    f"Source [{n}] ({slug}) could not be read to check a quotation ({reason})."
                )
            self._cache[n] = body or None
        return self._cache[n]


def _check_quote(span: str, cited: list[int], bodies: _Bodies) -> bool:
    fragments = _fragments(span)
    if not fragments:
        return True
    for n in cited:
        body = bodies.get(n)
        if body and all(f in body for f in fragments):
            return True
    return False


def verify(column: dict, pack: dict, *, article_text) -> GateResult:
    """Check a composed column against its evidence pack. Fails closed; see the module doc.

    ``article_text(slug) -> str`` returns an article's full text. It is called only for
    sources a quotation needs, at most once per source.
    """
    result = GateResult()
    errors = result.errors
    by_n = {s["n"]: s for s in pack.get("sources") or []}
    paragraphs = [p for p in (column.get("paragraphs") or []) if p and p.strip()]
    if not paragraphs:
        errors.append("The column is empty: write 4 to 6 paragraphs, each citing a source.")
        return result

    bodies = _Bodies(by_n, article_text, errors)
    cited_anywhere: set[int] = set()

    for i, paragraph in enumerate(paragraphs, 1):
        markers = _markers(paragraph)
        if not markers:
            errors.append(f"Paragraph {i} cites no source. Every paragraph needs a marker like [1].")
        unknown = sorted(set(markers) - set(by_n))
        if unknown:
            listed = ", ".join(f"[{n}]" for n in unknown)
            errors.append(
                f"Paragraph {i} cites {listed}, which is not in the sources. Cite only the listed numbers."
            )
        cited = sorted(set(markers) & set(by_n))
        cited_anywhere.update(cited)

        quotes = _quotes(paragraph)
        if quotes is None:
            errors.append(f"Paragraph {i} has unbalanced quotation marks; close every quotation.")
            continue
        for span in quotes:
            if not _check_quote(span, cited, bodies):
                errors.append(
                    f'Paragraph {i} quotes "{span.strip()}", which is not word for word in any '
                    f"source it cites. Copy the quotation exactly or paraphrase it without quotation marks."
                )

    title = column.get("title") or ""
    title_quotes = _quotes(title)
    if title_quotes is None:
        errors.append("The title has unbalanced quotation marks.")
    else:
        for span in title_quotes:
            if not _check_quote(span, sorted(cited_anywhere), bodies):
                errors.append(
                    f'The title quotes "{span.strip()}", which is not word for word in any source '
                    f"the column cites."
                )

    for n in sorted(set(by_n) - cited_anywhere):
        result.warnings.append(f"Source [{n}] ({by_n[n].get('slug', '')}) is never cited.")
    return result
