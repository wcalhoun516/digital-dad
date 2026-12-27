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


# ---------------------------------------------------------------------------
# Entity aliases: the curated synonym table is per-subject data too
# ---------------------------------------------------------------------------

# entity_aliases.ALIASES as it was on main at 318d08c, copied by hand.
MAIN_ALIASES = {
    "fed": "Federal Reserve",
    "federal reserve": "Federal Reserve",
    "treasury": "Treasury",
    "treasurys": "Treasury",
    "covid": "Covid",
    "covid-19": "Covid",
    "covid19": "Covid",
    "powell": "Jerome Powell",
    "jerome powell": "Jerome Powell",
    "ma": "Jack Ma",
    "jack ma": "Jack Ma",
    "bls": "Bureau of Labor Statistics",
    "bureau of labor statistics": "Bureau of Labor Statistics",
    "ecb": "European Central Bank",
    "european central bank": "European Central Bank",
}


def test_default_subject_alias_map_is_identical_to_main():
    from analysis import entity_aliases as ea

    assert dict(load_subject().aliases) == MAIN_ALIASES
    assert dict(ea.ALIASES) == MAIN_ALIASES


def test_aliases_are_optional(tmp_path):
    assert dict(load_subject(_write(tmp_path, ADA)).aliases) == {}


def test_alias_groups_flatten_to_lowercased_variants(tmp_path):
    groups = [
        {"canonical": "Port of Rotterdam", "variants": ["Rotterdam", "port of rotterdam"],
         "note": "the surname-style short form is unambiguous in her corpus"},
        {"canonical": "Maersk", "variants": ["A.P. Moller-Maersk"]},
    ]
    subject = load_subject(_write(tmp_path, {**ADA, "entity_aliases": groups}))
    assert dict(subject.aliases) == {
        "rotterdam": "Port of Rotterdam",
        "port of rotterdam": "Port of Rotterdam",
        "a.p. moller-maersk": "Maersk",
    }


@pytest.mark.parametrize(
    "groups",
    [
        {"fed": "Federal Reserve"},  # not a list of groups
        [{"variants": ["fed"]}],  # no canonical
        [{"canonical": " ", "variants": ["fed"]}],  # blank canonical
        [{"canonical": "Federal Reserve"}],  # no variants
        [{"canonical": "Federal Reserve", "variants": []}],  # empty variants
        [{"canonical": "Federal Reserve", "variants": [""]}],  # blank variant
        [{"canonical": "Federal Reserve", "variants": ["fed"], "nots": "typo"}],
        [{"canonical": "Federal Reserve", "variants": ["fed"], "note": 3}],
    ],
)
def test_malformed_alias_groups_fail_loud(tmp_path, groups):
    with pytest.raises(ValueError, match="entity_aliases"):
        load_subject(_write(tmp_path, {**ADA, "entity_aliases": groups}))


def test_a_variant_claimed_by_two_canonicals_fails_loud(tmp_path):
    groups = [
        {"canonical": "Jack Ma", "variants": ["Ma"]},
        {"canonical": "Yo-Yo Ma", "variants": ["ma"]},
    ]
    with pytest.raises(ValueError, match="'ma'"):
        load_subject(_write(tmp_path, {**ADA, "entity_aliases": groups}))


def test_a_variant_repeated_under_the_same_canonical_is_fine(tmp_path):
    groups = [{"canonical": "Fed", "variants": ["fed", "Fed"]}]
    subject = load_subject(_write(tmp_path, {**ADA, "entity_aliases": groups}))
    assert dict(subject.aliases) == {"fed": "Fed"}


# ---------------------------------------------------------------------------
# Choosing the subject without a code edit
# ---------------------------------------------------------------------------

def test_env_var_selects_another_subject_file(tmp_path, monkeypatch):
    monkeypatch.setenv("DIGITAL_DAD_SUBJECT", str(_write(tmp_path, ADA)))
    assert load_subject().name == "Prof. Ada Example"


def test_explicit_path_beats_the_env_var(tmp_path, monkeypatch):
    monkeypatch.setenv("DIGITAL_DAD_SUBJECT", str(tmp_path / "nobody.json"))
    assert load_subject(_write(tmp_path, ADA)).name == "Prof. Ada Example"


def test_env_var_naming_a_missing_file_fails_loud(tmp_path, monkeypatch):
    monkeypatch.setenv("DIGITAL_DAD_SUBJECT", str(tmp_path / "nobody.json"))
    with pytest.raises(FileNotFoundError, match="nobody.json"):
        load_subject()


# ---------------------------------------------------------------------------
# Alias maps a second subject writes are checked against canonicalize itself
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "variant",
    [" fed", "the fed", "fed's", "fed’s", "federal  reserve"],
)
def test_a_variant_canonicalize_can_never_look_up_fails_loud(variant):
    from analysis import entity_aliases as ea

    with pytest.raises(ValueError, match="can never match"):
        ea.check_aliases({variant: "Federal Reserve"})


def test_a_canonical_that_is_not_a_fixed_point_fails_loud():
    from analysis import entity_aliases as ea

    # canonicalize strips the leading "the", and nothing maps "federal reserve" back.
    with pytest.raises(ValueError, match="The Federal Reserve"):
        ea.check_aliases({"fed": "The Federal Reserve"})


def test_a_canonical_that_is_itself_an_alias_elsewhere_fails_loud():
    from analysis import entity_aliases as ea

    # "Fed" canonicalizes on to "Federal Reserve", so "Fed" is not a fixed point.
    with pytest.raises(ValueError, match="'Fed'"):
        ea.check_aliases({"fed": "Federal Reserve", "f.e.d.": "Fed"})


def test_the_committed_alias_map_passes_the_check():
    from analysis import entity_aliases as ea

    ea.check_aliases(MAIN_ALIASES)  # no raise


def test_a_bad_alias_map_in_the_chosen_subject_fails_at_import(tmp_path, monkeypatch):
    import importlib

    from analysis import entity_aliases as ea

    bad = {**ADA, "entity_aliases": [{"canonical": "The Federal Reserve", "variants": ["fed"]}]}
    monkeypatch.setenv("DIGITAL_DAD_SUBJECT", str(_write(tmp_path, bad)))
    try:
        with pytest.raises(ValueError, match="fixed point"):
            importlib.reload(ea)
    finally:
        monkeypatch.delenv("DIGITAL_DAD_SUBJECT")
        importlib.reload(ea)  # back to the committed profile for every later test
    assert dict(ea.ALIASES) == MAIN_ALIASES


# ---------------------------------------------------------------------------
# Byline names: the subject's own name and bio are not subjects he writes about
# ---------------------------------------------------------------------------

# The exclude sets as they were on main at 92a9316, copied by hand. Moving the subject's own
# byline into the profile must leave Dad's entity graph, stance and contradictions unchanged.
MAIN_GRAPH_EXCLUDE = frozenset({
    "getty images", "afp", "getty",
    "george calhoun", "calhoun", "rafael", "stevens",
})
MAIN_CONTRADICTIONS_EXCLUDE = frozenset({
    "George Calhoun", "Calhoun", "Rafael", "Stevens", "Getty Images", "AFP", "Photo",
})
MAIN_STANCE_EXCLUDE = MAIN_GRAPH_EXCLUDE | {
    "photo", "photographer", "photos", "illustration", "image",
}


def test_default_subject_byline_names():
    assert load_subject().byline_names == ("George Calhoun", "Calhoun", "Rafael", "Stevens")


def test_default_entity_graph_exclude_is_identical_to_main():
    from analysis import entity_graph as eg

    assert eg._DEFAULT_EXCLUDE == MAIN_GRAPH_EXCLUDE


def test_default_contradictions_exclude_is_identical_to_main():
    from analysis import contradictions as c

    assert c._DEFAULT_EXCLUDE == MAIN_CONTRADICTIONS_EXCLUDE


def test_default_entity_stance_exclude_is_identical_to_main():
    from analysis import entity_stance as es

    assert es._resolve_exclude(None) == MAIN_STANCE_EXCLUDE


@pytest.fixture
def ada_with_byline(tmp_path):
    data = {**ADA, "byline_names": ["Ada Example", "Example", "Rotterdam School"]}
    return load_subject(_write(tmp_path, data))


def test_a_second_subjects_byline_is_excluded_from_the_graph_and_calhoun_is_not(
    ada_with_byline,
):
    from analysis import entity_graph as eg

    exclude = eg.default_exclude(ada_with_byline)
    assert {"ada example", "example", "rotterdam school"} <= exclude
    assert {"getty images", "afp", "getty"} <= exclude  # page furniture stays
    assert not {"george calhoun", "calhoun", "rafael", "stevens"} & exclude


def test_a_second_subjects_byline_is_excluded_from_contradictions_and_calhoun_is_not(
    ada_with_byline,
):
    from analysis import contradictions as c

    exclude = c.default_exclude(ada_with_byline)
    assert {"Ada Example", "Example", "Rotterdam School"} <= exclude
    assert {"Getty Images", "AFP", "Photo"} <= exclude
    assert not {"George Calhoun", "Calhoun", "Rafael", "Stevens"} & exclude


def test_a_second_subjects_byline_drops_their_name_from_the_built_graph(ada_with_byline):
    from analysis import entity_graph as eg

    record = {"people": [["Ada Example", 3], ["Jerome Powell", 3]], "orgs": []}
    names = {n for n, _ in eg.article_entities(
        record, exclude=eg.default_exclude(ada_with_byline), aliases=False
    )}
    assert "Jerome Powell" in names
    assert "Ada Example" not in names


def test_byline_names_are_optional(tmp_path):
    assert load_subject(_write(tmp_path, ADA)).byline_names == ()


@pytest.mark.parametrize("key", ["byline_names", "author_names"])
@pytest.mark.parametrize("value", ["Ada Example", [""], ["  "], [3], {"Ada": 1}])
def test_name_lists_must_be_lists_of_nonblank_strings(tmp_path, key, value):
    with pytest.raises(ValueError, match=key):
        load_subject(_write(tmp_path, {**ADA, key: value}))


# ---------------------------------------------------------------------------
# Author names: which document authors are the subject (ingest authorship)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("author", "want"),
    [
        ("George Calhoun", True),
        ("GEORGE CALHOUN", True),
        ("Calhoun, George", True),
        ("Jane Smith", False),
        ("", False),
    ],
)
def test_default_subject_recognises_his_authorship_as_main_did(author, want):
    # main matched `"calhoun" in author.lower()` in the docx, epub and pdf handlers.
    assert load_subject().is_author(author) is want


def test_a_subject_with_no_author_names_owns_nothing_so_ingest_fails_closed(tmp_path):
    subject = load_subject(_write(tmp_path, ADA))
    assert subject.author_names == ()
    assert subject.is_author("Prof. Ada Example") is False


@pytest.fixture
def ada_author(tmp_path, monkeypatch):
    subject = load_subject(_write(tmp_path, {**ADA, "author_names": ["Example"]}))
    monkeypatch.setattr("ingest.extract.SUBJECT", subject)
    return subject


def test_ingest_files_the_second_subjects_docx_as_theirs(tmp_path, ada_author):
    from ingest.handlers.docx import extract_docx
    from tests.test_ingest_docx import para, write_docx

    core = {"title": "Ports", "creator": "Ada Example"}
    result = extract_docx(write_docx(tmp_path / "a.docx", para("Text."), core=core))
    assert result.meta["authorship"] != "other"
    assert not any("author" in w for w in result.warnings)


def test_ingest_files_a_calhoun_docx_as_other_for_a_second_subject(tmp_path, ada_author):
    from ingest.handlers.docx import extract_docx
    from tests.test_ingest_docx import para, write_docx

    core = {"title": "Money", "creator": "George Calhoun"}
    result = extract_docx(write_docx(tmp_path / "a.docx", para("Text."), core=core))
    assert result.meta["authorship"] == "other"
    assert any("not Prof. Ada Example" in w for w in result.warnings)


def test_ingest_files_a_calhoun_epub_as_other_for_a_second_subject(tmp_path, ada_author):
    from ingest.extract import extract
    from tests.test_ingest_epub import _one_chapter, write_epub

    args = _one_chapter(metadata={"title": "Money", "creator": "George Calhoun"})
    path = write_epub(tmp_path / "b.epub", args["chapters"], metadata=args["metadata"])
    result = extract(path)
    assert result.meta["authorship"] == "other"
    assert any("not Prof. Ada Example" in w for w in result.warnings)


def test_ingest_files_a_calhoun_pdf_as_other_for_a_second_subject(tmp_path, ada_author):
    pytest.importorskip("pypdf")
    from ingest.extract import extract
    from tests.test_ingest_pdf import write_pdf

    info = {"Title": "Money", "Author": "George Calhoun"}
    result = extract(write_pdf(tmp_path / "c.pdf", [["Text."]], info))
    assert result.meta["authorship"] == "other"
    assert any("not Prof. Ada Example" in w for w in result.warnings)
