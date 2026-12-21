"""Subject profile seam (roadmap #67).

Two promises:

1. **Nothing changes for Dad.** With the committed ``subjects/george-calhoun.json`` the
   psychoprofile and predictions prompts render byte-for-byte what they rendered before the
   refactor. The sha256 values below were captured from ``main`` at 318d08c, before any of
   this code existed. If one moves, the LLM sees a different prompt.
2. **A second subject needs no code edit.** Load a different profile and every prompt names
   that person and that outlet. None of them mentions Calhoun or Forbes.
"""

import hashlib
import json

import pytest

from analysis import predictions as pr
from analysis import psychoprofile as pp
from analysis import weekly_column as wc
from analysis.subject import Subject, load_subject


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


# ---------------------------------------------------------------------------
# 1. Byte-identical for the default subject
# ---------------------------------------------------------------------------

def test_default_subject_map_header_is_byte_identical_to_main():
    assert _sha(pp.MAP_HEADER) == (
        "1b40c1ba784da838cc0ce7b4501b7a972070569ffd3e66848d16d89878fcda98"
    )


def test_default_subject_reduce_prompt_is_byte_identical_to_main():
    text = pp.reduce_prompt(
        pp.SUBJECT, count=7, date_range="2019-01-01 to 2026-12-01", analyses="A"
    )
    assert _sha(text) == "e528a26d22c50f5bd0fb03646f447bf2e52cd6047cdf759d83ca33475f8fc24f"


def test_default_subject_extract_prompt_is_byte_identical_to_main():
    text = pr.extract_prompt(pr.SUBJECT, title="T", date="2024-05-01", body="B")
    assert _sha(text) == "f0a087fad10b95b17598d5143f71d01add5dc6ab50cad139fd28f8fd6b32ebe7"


def test_default_subject_verdict_prompt_is_byte_identical_to_main():
    text = pr.verdict_prompt(pr.SUBJECT, current_date="2026-12-21", predictions="P")
    assert _sha(text) == "ff4b70aa6b161daa4a236e0624d36be6b772b8030e03254c1865809b68eab4ad"


def test_default_subject_profile_heading_unchanged():
    head = pp.profile_md_head(pp.SUBJECT, count=186, date_range="2019-01 to 2026-12")
    assert head == (
        "# Psychoanalytic Author Profile: Dr. George Calhoun\n\n"
        "*Based on analysis of 186 Forbes articles (2019-01 to 2026-12)*\n\n"
    )


def test_weekly_column_default_author_is_the_default_subject():
    assert wc.DEFAULT_AUTHOR == "Dr. George Calhoun"


# ---------------------------------------------------------------------------
# 2. A second subject needs only a data file
# ---------------------------------------------------------------------------

ADA = {
    "name": "Prof. Ada Example",
    "outlet": "Economist",
    "role": "a weekly columnist",
    "topics": ["shipping", "ports"],
}


@pytest.fixture
def ada(tmp_path):
    path = tmp_path / "ada.json"
    path.write_text(json.dumps(ADA))
    return load_subject(path)


def _second_subject_texts(subject: Subject) -> dict[str, str]:
    return {
        "map_header": pp.map_header(subject),
        "reduce": pp.reduce_prompt(subject, count=3, date_range="d", analyses="A"),
        "profile_head": pp.profile_md_head(subject, count=3, date_range="d"),
        "extract": pr.extract_prompt(subject, title="T", date="2024-05-01", body="B"),
        "verdict": pr.verdict_prompt(subject, current_date="2026-12-21", predictions="P"),
    }


def test_second_subject_prompts_name_them_and_never_calhoun_or_forbes(ada):
    for where, text in _second_subject_texts(ada).items():
        assert "Prof. Ada Example" in text, where
        assert "Calhoun" not in text, where
        assert "Forbes" not in text, where


def test_second_subject_outlet_and_topics_reach_the_prompts(ada):
    texts = _second_subject_texts(ada)
    assert texts["map_header"].startswith(
        "You are analyzing the writing of Prof. Ada Example, a weekly columnist who writes "
        "about shipping and ports. "
    )
    assert texts["extract"].startswith(
        "You are analyzing an Economist article by Prof. Ada Example. "
    )
    assert "3 Economist articles" in texts["reduce"]
    assert "made by Prof. Ada Example in Economist articles" in texts["verdict"]


# ---------------------------------------------------------------------------
# Loading and validation
# ---------------------------------------------------------------------------

def _write(tmp_path, data) -> object:
    path = tmp_path / "s.json"
    path.write_text(json.dumps(data))
    return path


@pytest.mark.parametrize(
    ("topics", "want"),
    [
        ([], "a weekly columnist"),
        (["shipping"], "a weekly columnist who writes about shipping"),
        (["shipping", "ports"], "a weekly columnist who writes about shipping and ports"),
        (
            ["shipping", "ports", "tariffs"],
            "a weekly columnist who writes about shipping, ports, and tariffs",
        ),
    ],
)
def test_description_joins_topics_in_plain_english(tmp_path, topics, want):
    subject = load_subject(_write(tmp_path, {**ADA, "topics": topics}))
    assert subject.description == want


@pytest.mark.parametrize(
    ("outlet", "want"),
    [("Forbes", "a Forbes"), ("Economist", "an Economist"), ("Atlantic", "an Atlantic")],
)
def test_outlet_takes_the_right_indefinite_article(tmp_path, outlet, want):
    subject = load_subject(_write(tmp_path, {**ADA, "outlet": outlet}))
    assert subject.a_outlet == want


@pytest.mark.parametrize("key", ["name", "outlet", "role", "topics"])
def test_missing_key_fails_loud(tmp_path, key):
    data = {k: v for k, v in ADA.items() if k != key}
    with pytest.raises(ValueError, match=key):
        load_subject(_write(tmp_path, data))


@pytest.mark.parametrize("key", ["name", "outlet", "role"])
def test_blank_text_field_fails_loud(tmp_path, key):
    with pytest.raises(ValueError, match=key):
        load_subject(_write(tmp_path, {**ADA, key: "  "}))


@pytest.mark.parametrize("topics", ["shipping", [""], [3]])
def test_topics_must_be_a_list_of_nonblank_strings(tmp_path, topics):
    with pytest.raises(ValueError, match="topics"):
        load_subject(_write(tmp_path, {**ADA, "topics": topics}))


def test_unknown_key_fails_loud_so_a_typo_is_not_silently_ignored(tmp_path):
    with pytest.raises(ValueError, match="nmae"):
        load_subject(_write(tmp_path, {**ADA, "nmae": "typo"}))


def test_missing_file_names_the_path(tmp_path):
    with pytest.raises(FileNotFoundError, match="nobody.json"):
        load_subject(tmp_path / "nobody.json")


def test_default_file_is_the_committed_calhoun_profile():
    subject = load_subject()
    assert subject.name == "Dr. George Calhoun"
    assert subject.outlet == "Forbes"
