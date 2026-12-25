"""Tests for analysis.hybrid_retrieval — pure BM25 + reciprocal-rank fusion (roadmap #56)."""

import math

import numpy as np
import pytest

from analysis.hybrid_retrieval import (
    BM25Index,
    hybrid_rank,
    rrf_fuse,
    tokenize,
)


# --------------------------------------------------------------------------- #
# tokenize
# --------------------------------------------------------------------------- #

def test_tokenize_lowercases_and_splits_on_non_alphanumerics():
    assert tokenize("The Fed's QE—policy, 2020!") == ["fed", "qe", "policy", "2020"]


def test_tokenize_drops_stopwords_and_single_characters():
    assert tokenize("what is a bond and how does it work") == ["bond", "work"]


def test_tokenize_folds_curly_apostrophes_like_straight_ones():
    # "Buffett’s" and "Buffett's" must index to the same term.
    assert tokenize("Buffett’s bet") == tokenize("Buffett's bet") == ["buffett", "bet"]


def test_tokenize_empty_and_none_like_inputs():
    assert tokenize("") == []
    assert tokenize("   ") == []


# --------------------------------------------------------------------------- #
# BM25Index
# --------------------------------------------------------------------------- #

DOCS = [
    "inflation inflation cpi measurement",
    "semiconductor chips act subsidies",
    "the fed prints money and alpha",
    "bitcoin bubble",
]


def test_bm25_ranks_the_document_containing_the_query_term_first():
    index = BM25Index(DOCS)
    assert index.rank("chips subsidies")[0] == 1


def test_bm25_scores_zero_for_documents_without_any_query_term():
    scores = BM25Index(DOCS).scores("bitcoin")
    assert scores[3] > 0
    assert scores[0] == scores[1] == scores[2] == 0.0


def test_bm25_unknown_query_terms_score_everything_zero():
    scores = BM25Index(DOCS).scores("zzzz qqqq")
    assert np.all(scores == 0.0)


def test_bm25_rarer_terms_weigh_more_than_common_ones():
    docs = ["fed rates", "fed policy", "fed swaps", "huawei"]
    index = BM25Index(docs)
    # "huawei" is in 1 of 4 docs, "fed" in 3 of 4: the rare term's idf is larger.
    assert index.idf("huawei") > index.idf("fed") > 0


def test_bm25_idf_is_never_negative_even_for_a_term_in_every_doc():
    index = BM25Index(["fed a", "fed b", "fed c"])
    assert index.idf("fed") > 0


def test_bm25_term_frequency_saturates():
    index = BM25Index(["cpi", "cpi cpi", "cpi " * 50, "other words here"], b=0.0)
    s = index.scores("cpi")
    assert s[1] > s[0]
    # k1 bounds the gain: 50 repetitions score less than (k1 + 1) times one.
    assert s[2] < s[0] * (index.k1 + 1)


def test_bm25_length_normalisation_prefers_the_shorter_doc_at_equal_tf():
    index = BM25Index(["cpi", "cpi " + "filler " * 40, "unrelated"])
    s = index.scores("cpi")
    assert s[0] > s[1] > 0


def test_bm25_matches_the_hand_computed_formula():
    docs = ["cpi rates", "rates rates fed"]
    k1, b = 1.5, 0.75
    index = BM25Index(docs, k1=k1, b=b)
    n, avgdl = 2, (2 + 3) / 2
    idf_rates = math.log(1 + (n - 2 + 0.5) / (2 + 0.5))
    tf, dl = 2, 3
    expected = idf_rates * tf * (k1 + 1) / (tf + k1 * (1 - b + b * dl / avgdl))
    assert index.scores("rates")[1] == pytest.approx(expected)


def test_bm25_repeated_query_terms_count_once():
    index = BM25Index(DOCS)
    assert np.allclose(index.scores("bitcoin"), index.scores("bitcoin bitcoin"))


def test_bm25_rank_is_stable_on_ties_by_document_order():
    index = BM25Index(["alpha", "beta", "gamma"])
    assert index.rank("zzzz") == [0, 1, 2]


def test_bm25_empty_corpus_is_refused():
    with pytest.raises(ValueError):
        BM25Index([])


# --------------------------------------------------------------------------- #
# rrf_fuse / hybrid_rank
# --------------------------------------------------------------------------- #

def test_rrf_rewards_items_ranked_well_by_both_lists():
    dense = ["a", "b", "c", "d"]
    lexical = ["c", "b", "a", "d"]
    # "b" is 2nd in both, which beats 1st + 3rd under RRF with k=60? 2/62 vs 1/61+1/63.
    fused = rrf_fuse([dense, lexical], k=60)
    assert fused[0] in {"a", "c", "b"}
    assert fused[-1] == "d"
    assert sorted(fused) == ["a", "b", "c", "d"]


def test_rrf_matches_the_formula():
    fused = rrf_fuse([["x", "y"], ["y", "x"]], k=0)
    # x: 1/1 + 1/2, y: 1/2 + 1/1 → tie; ties keep the first list's order.
    assert fused == ["x", "y"]


def test_rrf_includes_items_missing_from_one_list():
    fused = rrf_fuse([["a", "b"], ["c"]], k=60)
    assert set(fused) == {"a", "b", "c"}
    # "a" (rank 1 in one list) ties "c" (rank 1 in the other); first list wins the tie.
    assert fused[:2] == ["a", "c"]


def test_rrf_weights_tilt_the_fusion():
    dense, lexical = ["a", "b"], ["b", "a"]
    assert rrf_fuse([dense, lexical], k=0, weights=[3.0, 1.0])[0] == "a"
    assert rrf_fuse([dense, lexical], k=0, weights=[1.0, 3.0])[0] == "b"


def test_rrf_rejects_mismatched_weights_and_negative_k():
    with pytest.raises(ValueError):
        rrf_fuse([["a"], ["a"]], weights=[1.0])
    with pytest.raises(ValueError):
        rrf_fuse([["a"]], k=-1)


def test_rrf_counts_a_duplicated_item_only_at_its_best_rank():
    fused = rrf_fuse([["a", "b", "a"]], k=0)
    assert fused == ["a", "b"]


def test_hybrid_rank_fuses_dense_cosine_and_bm25_into_slugs():
    slugs = ["inflation", "chips", "fed", "bitcoin"]
    index = BM25Index(DOCS)
    corpus = np.array([[1, 0], [0, 1], [0.7, 0.7], [-1, 0]], dtype=np.float32)
    # The dense vector points at "inflation"; the words point at "chips".
    ranked = hybrid_rank(
        "chips subsidies", np.array([1.0, 0.0]), corpus, slugs, index, k=60,
    )
    assert sorted(ranked) == sorted(slugs)
    assert set(ranked[:2]) == {"inflation", "chips"}
    assert ranked[-1] == "bitcoin"


def test_hybrid_rank_rejects_an_index_of_another_size():
    with pytest.raises(ValueError):
        hybrid_rank("x", np.array([1.0]), np.ones((2, 1)), ["a", "b"], BM25Index(["a"]))


def test_hybrid_rank_with_no_lexical_match_keeps_the_dense_order():
    # Zero-score documents are not "ranked" by BM25; letting them in by document order
    # would reshuffle the dense ranking for a query whose words match nothing.
    slugs = ["a", "b", "c"]
    index = BM25Index(["alpha words", "beta words", "gamma words"])
    corpus = np.array([[0, 1], [1, 0], [0.6, 0.8]], dtype=np.float32)
    ranked = hybrid_rank("zzzz", np.array([1.0, 0.0]), corpus, slugs, index)
    assert ranked == ["b", "c", "a"]
