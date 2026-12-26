"""Tests for analysis/pack_relevance.py — is a retrieved article on the column's subject?

Synthetic vectors only. The live index is read only by ``load_index``, tested here on files
written to ``tmp_path``. No conductor, no network, no corpus.
"""

import json

import numpy as np
import pytest

from analysis.pack_relevance import IndexMisaligned, load_index, subject_relevance


def _position(*slugs):
    return {"id": "pos:widgets", "subject": "widgets",
            "claims": [{"slug": s, "claim": f"claim in {s}"} for s in slugs]}


# Three topics on orthogonal axes, plus a shared offset every article carries (the corpus
# "hub" direction that raw cosine would reward).
HUB = np.array([5.0, 5.0, 5.0, 0.0])
VECTORS = np.array([
    HUB + [1.0, 0.0, 0.0, 0.1],   # w1  widgets
    HUB + [0.9, 0.1, 0.0, 0.0],   # w2  widgets
    HUB + [0.0, 1.0, 0.0, 0.0],   # g1  gadgets
    HUB + [0.0, 0.0, 1.0, 0.0],   # o1  oil
    HUB + [0.95, 0.0, 0.05, 0.0], # w3  widgets, never claimed
])
SLUGS = ["w1", "w2", "g1", "o1", "w3"]


class TestSubjectRelevance:
    def test_an_on_subject_article_outscores_an_off_subject_one(self):
        score = subject_relevance(_position("w1", "w2"), VECTORS, SLUGS)
        assert score("w3") > 0.5
        assert score("o1") < 0
        assert score("g1") < 0

    def test_scores_are_centred_so_the_shared_hub_does_not_count(self):
        # Raw cosine of oil against the widget centroid is ~0.98, because every vector
        # shares the hub. Centring on the corpus mean is what makes it negative (ADR: sbert
        # hubness, 2026-12-19).
        raw = VECTORS[3] @ VECTORS[:2].mean(0) / (
            np.linalg.norm(VECTORS[3]) * np.linalg.norm(VECTORS[:2].mean(0)))
        assert raw > 0.9
        assert subject_relevance(_position("w1", "w2"), VECTORS, SLUGS)("o1") < 0

    def test_an_article_missing_from_the_index_scores_none(self):
        score = subject_relevance(_position("w1"), VECTORS, SLUGS)
        assert score("never-indexed") is None

    def test_a_position_with_no_indexed_claim_article_scores_none_for_everything(self):
        # Nothing to anchor the subject: the caller must treat every passage as unproven.
        score = subject_relevance(_position("gone"), VECTORS, SLUGS)
        assert score("w1") is None
        assert score("o1") is None

    def test_claims_repeated_from_one_article_do_not_weight_it(self):
        # Ten claims from w1 and one from g1 is a two-article subject, not a w1 subject.
        many = _position(*(["w1"] * 10 + ["g1"]))
        once = _position("w1", "g1")
        assert subject_relevance(many, VECTORS, SLUGS)("o1") == pytest.approx(
            subject_relevance(once, VECTORS, SLUGS)("o1"))

    def test_scores_are_plain_floats(self):
        value = subject_relevance(_position("w1"), VECTORS, SLUGS)("w3")
        assert type(value) is float  # json.dumps refuses numpy scalars

    def test_misaligned_index_fails_loud(self):
        with pytest.raises(IndexMisaligned):
            subject_relevance(_position("w1"), VECTORS, SLUGS[:-1])


class TestLoadIndex:
    def _write(self, tmp_path, vectors, articles):
        np.save(tmp_path / "embeddings.npy", np.asarray(vectors, dtype=np.float32))
        (tmp_path / "meta.json").write_text(json.dumps(
            {"hash": "h", "model": "sbert-mpnet-v2", "articles": articles}))
        return tmp_path / "embeddings.npy", tmp_path / "meta.json"

    def test_reads_vectors_and_slugs_in_row_order(self, tmp_path):
        paths = self._write(tmp_path, [[1, 0], [0, 1]], [{"slug": "a"}, {"slug": "b"}])
        vectors, slugs = load_index(*paths)
        assert slugs == ["a", "b"]
        assert vectors.shape == (2, 2)

    def test_row_count_mismatch_fails_loud(self, tmp_path):
        # A half-rewritten index would pair every slug with the wrong article's vector.
        paths = self._write(tmp_path, [[1, 0], [0, 1]], [{"slug": "a"}])
        with pytest.raises(IndexMisaligned):
            load_index(*paths)

    def test_missing_index_names_the_command_that_builds_it(self, tmp_path):
        with pytest.raises(FileNotFoundError, match="semantic_search"):
            load_index(tmp_path / "nope.npy", tmp_path / "nope.json")
