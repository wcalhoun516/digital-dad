"""Context-safe batching and tolerant JSON parsing for local-LLM calls.

Pure helpers, no network. Two failure modes motivated them (plan 2026-12-01, roadmap #64):

- **Prompts that overflow the model's window.** Ollama does not reject an oversize prompt;
  it keeps only what fits and drops the *oldest* tokens, which in a prompt that opens with
  its instructions are the instructions. ``pack`` keeps every batch under a token budget.
- **Replies that are JSON, just not *only* JSON.** Local models wrap arrays in code fences,
  open with "Here is the analysis:", or run out of ``max_tokens`` mid-array. ``extract_json``
  reads all three instead of discarding the reply.
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Iterable, TypeVar

from .utils import log

T = TypeVar("T")

_DECODER = json.JSONDecoder()
_FENCE = re.compile(r"```[A-Za-z0-9_-]*\s*\n?(.*?)```", re.DOTALL)
_WS = " \t\r\n"


def estimate_tokens(text: str) -> int:
    """Rough token count: 4 characters per token, the repo's standing heuristic.

    Measured against gemma4 on this corpus (2026-12-14) it overestimates by ~15–20%,
    which is the safe direction for a budget.
    """
    return len(text) // 4


def pack(items: Iterable[T], budget: int, size_of: Callable[[T], int]) -> list[list[T]]:
    """Greedily group ``items`` into batches whose summed ``size_of`` stays within ``budget``.

    Order is preserved and no item is split. An item larger than the budget on its own
    goes into a batch by itself, with a warning: the caller must shrink it, because
    sending it as-is will still overflow.
    """
    if budget <= 0:
        raise ValueError(f"budget must be positive, got {budget}")
    batches: list[list[T]] = []
    current: list[T] = []
    used = 0
    for item in items:
        size = size_of(item)
        if size > budget:
            log.warning("item of size %d exceeds the batch budget %d; sending it alone", size, budget)
            if current:
                batches.append(current)
            batches.append([item])
            current, used = [], 0
            continue
        if current and used + size > budget:
            batches.append(current)
            current, used = [], 0
        current.append(item)
        used += size
    if current:
        batches.append(current)
    return batches


def _candidates(text: str) -> list[str]:
    """Fenced blocks first (the model's own statement of where the JSON is), then the whole reply."""
    return [m.group(1) for m in _FENCE.finditer(text)] + [text]


def _largest_complete(text: str, opener: str, kind: type) -> tuple[Any, int, int] | None:
    """``(value, span, start)`` of the longest-span ``kind`` that decodes from an ``opener``.

    Longest span wins so a "[1]" footnote in a preamble loses to the real array, and a
    nested list inside the real array never displaces it.
    """
    best: tuple[Any, int, int] | None = None
    skip_until = -1
    for match in re.finditer(re.escape(opener), text):
        start = match.start()
        if start < skip_until:
            continue
        try:
            value, end = _DECODER.raw_decode(text, start)
        except json.JSONDecodeError:
            continue
        if isinstance(value, kind):
            skip_until = end
            if best is None or end - start > best[1]:
                best = (value, end - start, start)
    return best


def _salvage_array(text: str) -> tuple[list, int] | None:
    """``(elements, start)``: the complete leading objects of the first array cut off
    before its closing ``]``.

    Only a ``[`` that never closes is a salvage candidate; complete arrays are
    ``_largest_complete``'s job. The *first* such ``[`` wins, because a later one is
    usually a list nested inside an earlier element.
    """
    for match in re.finditer(r"\[", text):
        try:
            _DECODER.raw_decode(text, match.start())
            continue  # closes: not a cut-off array
        except json.JSONDecodeError:
            pass
        pos = match.end()
        elements: list = []
        while True:
            while pos < len(text) and text[pos] in _WS:
                pos += 1
            try:
                value, pos = _DECODER.raw_decode(text, pos)
            except json.JSONDecodeError:
                break
            elements.append(value)
            while pos < len(text) and text[pos] in _WS:
                pos += 1
            if pos < len(text) and text[pos] == ",":
                pos += 1
                continue
            break
        # A salvage of bare scalars ("[1, 2" in prose) is not an analysis.
        if elements and all(isinstance(e, dict) for e in elements):
            return elements, match.start()
    return None


def extract_json(text: str | None, kind: str = "array") -> Any | None:
    """Pull a JSON array (``kind="array"``) or object (``kind="object"``) out of a model reply.

    Tolerates code fences, prose before and after, and (for arrays) a reply cut off
    mid-array, salvaging the elements that arrived complete. Returns ``None``, never
    raises, when nothing usable is there.
    """
    if kind not in ("array", "object"):
        raise ValueError(f"kind must be 'array' or 'object', got {kind!r}")
    if not text:
        return None
    opener, want = ("[", list) if kind == "array" else ("{", dict)
    for candidate in _candidates(text):
        found = _largest_complete(candidate, opener, want)
        if kind == "array":
            salvaged = _salvage_array(candidate)
            if salvaged is not None and (
                found is None
                # The complete array starts inside a cut-off outer one: it is nested
                # in an element (e.g. a "rhetorical_devices" list), not the answer.
                or salvaged[1] < found[2]
                # A complete array with no objects ("[1]") is likelier a footnote.
                or not any(isinstance(e, dict) for e in found[0])
            ):
                return salvaged[0]
        if found is not None:
            return found[0]
    return None
