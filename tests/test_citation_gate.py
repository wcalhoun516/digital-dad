"""Tests for analysis/citation_gate.py — the weekly column's publish gate (roadmap #46).

Pure and offline. Article text comes in through the injected ``article_text(slug)`` seam, so
nothing here reads ``data/raw``. Synthetic content throughout — no real family text.
"""

from analysis.citation_gate import GateResult, normalize_for_match, verify

BODIES = {
    "alpha": "Markets are not machines. The case against an easy fix is strong, "
    "and it stays strong.",
    # A glued body, the way the corpus really looks where markup was stripped.
    "beta": "Thecaseagainstanintervention is rarely made. "
    "Regulators—like everyone—respond to incentives.",
    "gamma": "Nothing in this one is ever quoted by the column.",
}


def _pack(*slugs):
    return {"sources": [{"n": i, "slug": s, "title": f"T {s}"} for i, s in enumerate(slugs, 1)]}


def _column(*paragraphs, title="A title"):
    return {"title": title, "paragraphs": list(paragraphs), "markers": []}


def _text(slug):
    return BODIES[slug]


def _errors(column, pack=None, article_text=_text):
    return verify(column, pack or _pack("alpha", "beta", "gamma"), article_text=article_text).errors


# --------------------------------------------------------------------------- #
# normalize_for_match
# --------------------------------------------------------------------------- #


def test_normalize_drops_all_whitespace_not_just_collapses_it():
    assert normalize_for_match("the case  against\nan") == normalize_for_match("thecaseagainstan")


def test_normalize_unifies_curly_quotes_dashes_and_case():
    assert normalize_for_match("It’s “fine” — Mostly") == normalize_for_match(
        "it's \"fine\" - mostly"
    )


def test_normalize_drops_quote_marks_so_inner_quotes_need_not_survive():
    # Real body (2026-12-18 probe): warns specifically against “phantom billing” - defined as
    body = "warns specifically against \u201cphantom billing\u201d - defined as"
    assert normalize_for_match("warns specifically against phantom billing - defined as") in (
        normalize_for_match(body)
    )
    nested = normalize_for_match("against \u2018phantom billing\u2019 - defined")
    assert nested in normalize_for_match(body)


def test_quote_of_a_passage_with_inner_quotes_passes():
    pack = {"sources": [{"n": 1, "slug": "delta"}]}
    body = "Then he said that \u201cwe do not expect a recession.\u201d Nobody listened."
    column = _column("He said \u201cthat we do not expect a recession\u201d [1].")
    assert verify(column, pack, article_text=lambda slug: body).errors == []


def test_normalize_applies_nfkc():
    # Fullwidth forms: case-folding alone leaves these as they are; NFKC does not.
    assert normalize_for_match("Ｆｅｄ ２０２６") == normalize_for_match("fed 2026")


def test_normalize_keeps_words_distinct():
    assert normalize_for_match("not machines") != normalize_for_match("now machines")


# --------------------------------------------------------------------------- #
# Rule: the column is not empty
# --------------------------------------------------------------------------- #


def test_empty_column_is_an_error():
    result = verify(_column(), _pack("alpha"), article_text=_text)
    assert not result.ok
    assert result.errors


def test_blank_paragraphs_only_is_an_error():
    assert _errors(_column("   ", ""))


# --------------------------------------------------------------------------- #
# Rule: every marker resolves to a source in the pack
# --------------------------------------------------------------------------- #


def test_marker_with_no_source_names_the_number():
    errors = _errors(_column("A point [1].", "Another point [7]."))
    assert len(errors) == 1
    assert "[7]" in errors[0]


def test_markers_are_read_from_paragraphs_not_the_precomputed_list():
    column = {"title": "t", "paragraphs": ["A point [9]."], "markers": [1]}
    assert any("[9]" in e for e in _errors(column))


# --------------------------------------------------------------------------- #
# Rule: every paragraph carries a marker (the title is exempt)
# --------------------------------------------------------------------------- #


def test_paragraph_without_marker_names_its_index():
    errors = _errors(_column("Cited [1].", "Uncited claim.", "Cited too [2]."))
    assert len(errors) == 1
    assert "paragraph 2" in errors[0].lower()


def test_title_needs_no_marker():
    assert _errors(_column("Cited [1].", title="No marker in this title")) == []


# --------------------------------------------------------------------------- #
# Rule: quoted spans appear verbatim in a cited article
# --------------------------------------------------------------------------- #


def test_verbatim_quote_in_cited_source_passes():
    assert _errors(_column('As I wrote, "the case against an easy fix" holds [1].')) == []


def test_quote_not_in_cited_source_is_an_error_quoting_the_span():
    errors = _errors(_column('I said "markets are always efficient machines" once [1].'))
    assert len(errors) == 1
    assert "markets are always efficient machines" in errors[0]


def test_quote_present_only_modulo_glued_words_passes():
    assert _errors(_column('"The case against an intervention" is rare [2].')) == []


def test_curly_quoted_span_is_checked():
    errors = _errors(_column("I wrote “regulators never respond to incentives” [2]."))
    assert len(errors) == 1
    assert "regulators never respond to incentives" in errors[0]


def test_curly_quote_matches_body_with_em_dashes():
    assert _errors(_column("“Regulators — like everyone — respond” [2].")) == []


def test_short_scare_quotes_are_not_checked():
    assert _errors(_column('This "fix" is no "fix at all" [1].')) == []


def test_quote_in_either_of_two_cited_sources_passes():
    assert _errors(_column('"The case against an intervention" again [1][2].')) == []


def test_quote_only_in_an_uncited_source_fails():
    errors = _errors(_column('"The case against an intervention" again [1][3].'))
    assert len(errors) == 1
    assert "intervention" in errors[0]


def test_trailing_punctuation_inside_the_quote_is_tolerated():
    assert _errors(_column('He wrote "markets are not machines." [1]')) == []


def test_marker_inside_quote_is_ignored_for_matching():
    assert _errors(_column('"markets are not machines [1]" indeed.')) == []


def test_ellipsis_quote_needs_every_fragment_in_the_source():
    assert _errors(_column('"The case against an easy fix … stays strong" [1].')) == []
    errors = _errors(_column('"The case against an easy fix ... stays weak forever" [1].'))
    assert len(errors) == 1


def test_unbalanced_quote_marks_fail_closed():
    errors = _errors(_column('He wrote "markets are not machines and then never closed it [1].'))
    assert len(errors) == 1
    assert "unbalanced" in errors[0]


def test_quote_in_title_must_appear_in_some_cited_source():
    assert _errors(_column("Cited [1].", title='"Markets are not machines"')) == []
    errors = _errors(_column("Cited [1].", title='"Markets are perfect little machines"'))
    assert len(errors) == 1
    assert "title" in errors[0]


def test_article_text_failure_fails_closed():
    def broken(slug):
        raise FileNotFoundError(slug)

    errors = _errors(_column('"Markets are not machines" [1].'), article_text=broken)
    assert any("alpha" in e for e in errors)  # the unreadable source is named
    assert any("Markets are not machines" in e for e in errors)  # and so is the unchecked quote


def test_empty_article_text_fails_closed():
    errors = _errors(_column('"Markets are not machines" [1].'), article_text=lambda slug: "")
    assert errors


def test_article_text_not_fetched_when_nothing_is_quoted():
    def boom(slug):
        raise AssertionError("should not be called")

    assert _errors(_column("Paraphrase only [1]."), article_text=boom) == []


# --------------------------------------------------------------------------- #
# Uncited sources are a warning, not an error; the result shape
# --------------------------------------------------------------------------- #


def test_uncited_source_is_a_warning_not_an_error():
    result = verify(_column("Cited [1]."), _pack("alpha", "beta"), article_text=_text)
    assert result.ok
    assert result.errors == []
    assert any("[2]" in w for w in result.warnings)


def test_result_ok_tracks_errors():
    assert GateResult(errors=[]).ok
    assert not GateResult(errors=["x"]).ok


def test_errors_are_strings_usable_as_compose_feedback():
    errors = _errors(_column("Uncited.", "Bad [9]."))
    assert errors and all(isinstance(e, str) and e for e in errors)
