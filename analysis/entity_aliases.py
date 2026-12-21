"""Entity surface-form canonicalization (roadmap #14, alias-merge slice).

The spaCy extractor emits many spellings for the same subject — ``the Federal Reserve``,
``The Federal Reserve``, ``Federal Reserve`` and ``Fed`` are four separate strings for one
institution — so downstream builders split a single subject across several nodes. This module
is the one, transparent place that collapses those variants onto a canonical display name.

Two rules, applied in order (both pure/offline, stdlib only):

1. **Strip a single leading "the"** (case-insensitive) — safe for org names like
   ``the New York Stock Exchange`` while leaving mid-name "the" (``Bank of the West``) alone.
2. **Curated alias map** (:data:`ALIASES`, lowercased keys) — a small, corpus-specific,
   owner-editable table of known synonyms for the subject's beat. Anything not in the map
   passes through with only whitespace normalized and its original casing preserved.

The map is per-subject data: the ``entity_aliases`` groups in the subject file
(``subjects/george-calhoun.json``, loaded by :mod:`analysis.subject`, roadmap #67). It is
deliberately conservative and hand-checked against the committed ``entity_graph.json``
(``Powell`` → ``Jerome Powell`` and ``Ma`` → ``Jack Ma`` are corpus-specific: in this archive
those surnames are unambiguous). Extend or trim it in that file; every consumer picks up the
change on its next (offline) rebuild.
"""

import re

from .subject import load_subject

# Lowercased source spelling -> canonical display name, from the subject file. Applied *after*
# the leading-"the" strip, so e.g. "The Federal Reserve" -> "Federal Reserve" -> "Federal
# Reserve" (identity here) and "the Fed" -> "Fed" -> "Federal Reserve". Every canonical value
# must itself be a fixed point (canonicalize(value) == value) — see test_alias_map_hygiene.
ALIASES = load_subject().aliases

_LEADING_THE = re.compile(r"^the\s+", re.IGNORECASE)
# Trailing possessive: straight or curly apostrophe + optional s. The extractor's own
# normalizer only strips the *straight* "'s", so "Federal Reserve’s" (curly) leaks through as a
# separate entity; catch both here.
_POSSESSIVE = re.compile(r"[’']s?$")


def _strip_leading_the(name: str) -> str:
    """Drop a single leading "the " (case-insensitive), unless it would empty the name."""
    stripped = _LEADING_THE.sub("", name, count=1)
    return stripped if stripped else name


def _strip_possessive(name: str) -> str:
    """Drop a trailing possessive (``'s`` / ``’s`` / apostrophe), unless it empties the name."""
    stripped = _POSSESSIVE.sub("", name).strip()
    return stripped if stripped else name


def _surface(name: str) -> str:
    """Everything :func:`canonicalize` does before the alias lookup."""
    name = re.sub(r"\s+", " ", name or "").strip()
    if not name:
        return ""
    name = _strip_possessive(name)
    return _strip_leading_the(name).strip()


def _lookup(name: str, aliases) -> str:
    surface = _surface(name)
    return aliases.get(surface.lower(), surface) if surface else ""


def canonicalize(name: str) -> str:
    """Map an extracted entity surface form onto its canonical display name.

    Whitespace-normalizes, strips a trailing possessive and a leading "the", then applies the
    curated :data:`ALIASES` table (case-insensitive). Unknown names pass through with original
    casing preserved. Blank input returns ``""``.
    """
    return _lookup(name, ALIASES)


def check_aliases(aliases) -> None:
    """Raise ``ValueError`` if an alias map can't work the way :func:`canonicalize` uses it.

    A key that ``canonicalize`` would rewrite before the lookup (padding, a leading "the", a
    possessive, doubled spaces) can never match. A canonical name must be a fixed point, or
    the display name would itself be rewritten. ``test_alias_map_hygiene`` checks the
    committed map; this checks whichever subject file is loaded, at import.
    """
    for key in aliases:
        if _surface(key).lower() != key:
            raise ValueError(
                f"entity alias {key!r} can never match: canonicalize looks up "
                f"{_surface(key).lower()!r}"
            )
    for canonical in set(aliases.values()):
        if _lookup(canonical, aliases) != canonical:
            raise ValueError(
                f"entity alias canonical {canonical!r} is not a fixed point: it canonicalizes "
                f"to {_lookup(canonical, aliases)!r}"
            )


check_aliases(ALIASES)
