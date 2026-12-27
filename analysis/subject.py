"""The subject profile: who the archive is about, as data rather than literals (roadmap #67).

Prompts that name the author ("You are analyzing the writing of Dr. George Calhoun, a prolific
Forbes contributor who writes about …") read these fields instead of hard-coding them, so a
second subject is a new file under ``subjects/``, not a code edit (``goals.md`` § *Assume a
second subject*).

The file is small JSON with four required keys and three optional keys:

``name``    how prompts name the author ("Dr. George Calhoun")
``outlet``  where the writing appeared ("Forbes"), used as "a Forbes article"
``role``    a noun phrase for who they are ("a prolific Forbes contributor")
``topics``  what they write about, joined in plain English after "who writes about"
``entity_aliases``  optional; the curated synonym groups ``entity_aliases.canonicalize``
            applies, as ``[{"canonical", "variants", "note"?}]``. Which surnames are
            unambiguous ("Powell" means Jerome Powell) depends on whose corpus this is.
``byline_names``  optional; names from the subject's own byline and bio ("George Calhoun",
            "Stevens") that the entity extractor picks up. The entity graph, stance and
            contradictions modules drop them: they are page furniture, not what the
            subject writes *about*.
``author_names``  optional; how the subject appears in a document's author metadata. Ingest
            files a ``.docx``/``.epub``/``.pdf`` as theirs only when its author contains one
            of these (case-insensitive). None given means nothing is theirs: every
            document is filed ``other`` for a reviewer, which fails closed.

``load_subject()`` reads ``$DIGITAL_DAD_SUBJECT`` when it is set (a path to another
subject's file), else the committed Calhoun profile. An explicit ``path`` beats both.

Unknown or missing keys and blank values raise ``ValueError``. A typo must fail loud rather
than quietly render a prompt with a hole in it. Pure and offline (stdlib only).

Still not covered: the prompts' pronouns ("he", "his"), the training and Ask Dad persona
prompts, and ingest's default authorship value ``"george"`` (a manifest schema value).
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType

SUBJECTS_DIR = Path(__file__).resolve().parent.parent / "subjects"
DEFAULT_SUBJECT_FILE = SUBJECTS_DIR / "george-calhoun.json"
SUBJECT_ENV_VAR = "DIGITAL_DAD_SUBJECT"

_TEXT_KEYS = ("name", "outlet", "role")
_KEYS = (*_TEXT_KEYS, "topics")
_NAME_LIST_KEYS = ("byline_names", "author_names")
_OPTIONAL_KEYS = ("entity_aliases", *_NAME_LIST_KEYS)
_ALIAS_GROUP_KEYS = {"canonical", "variants", "note"}


@dataclass(frozen=True)
class Subject:
    name: str
    outlet: str
    role: str
    topics: tuple[str, ...]
    # Lowercased surface form -> canonical display name (read-only).
    aliases: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    byline_names: tuple[str, ...] = ()
    author_names: tuple[str, ...] = ()

    def is_author(self, author: str) -> bool:
        """True when a document's *author* metadata names the subject.

        A case-insensitive substring match on ``author_names``, so "Calhoun, George" and
        "GEORGE CALHOUN" both count. A namesake counts too; the review CLI is the gate.
        """
        author = author.lower()
        return any(name.lower() in author for name in self.author_names)

    @property
    def description(self) -> str:
        """``role``, plus "who writes about a, b, and c" when there are topics."""
        if not self.topics:
            return self.role
        return f"{self.role} who writes about {_join(self.topics)}"

    @property
    def a_outlet(self) -> str:
        """The outlet with its indefinite article: "a Forbes", "an Economist".

        A first-letter vowel rule. It is wrong for names read with a leading vowel *sound*
        ("an MIT"); rename the outlet in the file if that matters.
        """
        article = "an" if self.outlet[:1].lower() in "aeiou" else "a"
        return f"{article} {self.outlet}"


def _join(items: tuple[str, ...]) -> str:
    if len(items) <= 2:
        return " and ".join(items)
    return f"{', '.join(items[:-1])}, and {items[-1]}"


def load_subject(path: Path | str | None = None) -> Subject:
    """Read and validate a subject profile.

    *path*, else ``$DIGITAL_DAD_SUBJECT``, else the committed Calhoun profile.
    """
    if path is None:
        path = os.environ.get(SUBJECT_ENV_VAR) or DEFAULT_SUBJECT_FILE
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"subject profile not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: a subject profile is a JSON object")

    unknown = sorted(set(data) - set(_KEYS) - set(_OPTIONAL_KEYS))
    if unknown:
        raise ValueError(
            f"{path}: unknown key(s) {unknown}; expected {list(_KEYS + _OPTIONAL_KEYS)}"
        )
    missing = [k for k in _KEYS if k not in data]
    if missing:
        raise ValueError(f"{path}: missing key(s) {missing}")

    for key in _TEXT_KEYS:
        value = data[key]
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{path}: {key!r} must be a non-blank string")

    topics = data["topics"]
    if not isinstance(topics, list) or not all(
        isinstance(t, str) and t.strip() for t in topics
    ):
        raise ValueError(f"{path}: 'topics' must be a list of non-blank strings")

    return Subject(
        name=data["name"],
        outlet=data["outlet"],
        role=data["role"],
        topics=tuple(topics),
        aliases=MappingProxyType(_alias_map(path, data.get("entity_aliases", []))),
        byline_names=_name_list(path, data, "byline_names"),
        author_names=_name_list(path, data, "author_names"),
    )


def _name_list(path: Path, data: dict, key: str) -> tuple[str, ...]:
    names = data.get(key, [])
    if not isinstance(names, list) or not all(isinstance(n, str) and n.strip() for n in names):
        raise ValueError(f"{path}: {key!r} must be a list of non-blank strings")
    return tuple(names)


def _alias_map(path: Path, groups) -> dict[str, str]:
    """Flatten ``[{"canonical", "variants", "note"?}]`` into ``{variant.lower(): canonical}``."""
    where = f"{path}: 'entity_aliases'"
    if not isinstance(groups, list):
        raise ValueError(f"{where} must be a list of alias groups")
    aliases: dict[str, str] = {}
    for i, group in enumerate(groups):
        if not isinstance(group, dict):
            raise ValueError(f"{where}[{i}] must be an object")
        unknown = sorted(set(group) - _ALIAS_GROUP_KEYS)
        if unknown:
            raise ValueError(f"{where}[{i}]: unknown key(s) {unknown}")
        canonical = group.get("canonical")
        if not isinstance(canonical, str) or not canonical.strip():
            raise ValueError(f"{where}[{i}]: 'canonical' must be a non-blank string")
        variants = group.get("variants")
        if not isinstance(variants, list) or not variants or not all(
            isinstance(v, str) and v.strip() for v in variants
        ):
            raise ValueError(f"{where}[{i}]: 'variants' must be a non-empty list of strings")
        if not isinstance(group.get("note", ""), str):
            raise ValueError(f"{where}[{i}]: 'note' must be a string")
        for variant in variants:
            key = variant.lower()
            if aliases.get(key, canonical) != canonical:
                raise ValueError(
                    f"{where}: {key!r} is claimed by both {aliases[key]!r} and {canonical!r}"
                )
            aliases[key] = canonical
    return aliases
