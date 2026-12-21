"""The subject profile: who the archive is about, as data rather than literals (roadmap #67).

Prompts that name the author ("You are analyzing the writing of Dr. George Calhoun, a prolific
Forbes contributor who writes about …") read these fields instead of hard-coding them, so a
second subject is a new file under ``subjects/``, not a code edit (``goals.md`` § *Assume a
second subject*).

The file is small JSON with exactly four keys:

``name``    how prompts name the author ("Dr. George Calhoun")
``outlet``  where the writing appeared ("Forbes"), used as "a Forbes article"
``role``    a noun phrase for who they are ("a prolific Forbes contributor")
``topics``  what they write about, joined in plain English after "who writes about"

Unknown or missing keys and blank values raise ``ValueError``. A typo must fail loud rather
than quietly render a prompt with a hole in it. Pure and offline (stdlib only).

Still not covered: the prompts' pronouns ("he", "his") and the entity alias map.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

SUBJECTS_DIR = Path(__file__).resolve().parent.parent / "subjects"
DEFAULT_SUBJECT_FILE = SUBJECTS_DIR / "george-calhoun.json"

_TEXT_KEYS = ("name", "outlet", "role")
_KEYS = (*_TEXT_KEYS, "topics")


@dataclass(frozen=True)
class Subject:
    name: str
    outlet: str
    role: str
    topics: tuple[str, ...]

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
    """Read and validate a subject profile (default: the committed Calhoun profile)."""
    path = Path(path) if path is not None else DEFAULT_SUBJECT_FILE
    if not path.is_file():
        raise FileNotFoundError(f"subject profile not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: a subject profile is a JSON object")

    unknown = sorted(set(data) - set(_KEYS))
    if unknown:
        raise ValueError(f"{path}: unknown key(s) {unknown}; expected {list(_KEYS)}")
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
    )
