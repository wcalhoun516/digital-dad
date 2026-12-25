"""Tests for analysis.retrieval_compare — dense vs BM25 vs hybrid on the gold set (roadmap #56)."""

import json

import numpy as np
import pytest

from analysis import retrieval_compare as rc

SLUGS = ["inflation", "chips", "fed", "crypto"]
DOCS = [
    "Inflation and the CPI\ninflation measurement cpi",
    "The CHIPS Act\nsemiconductor subsidies",
    "The Fed prints alpha\nmonetary policy money",
    "Crypto fantasy\nbitcoin speculation",
]
# Dense vectors that point the "wrong" way for the first two queries, so the arms differ.
CORPUS = np.array([[1, 0, 0], [0, 1, 0], [0, 0, 1], [0.6, 0.8, 0]], dtype=np.float64)
QUERIES = [
    {"query": "semiconductor subsidies", "relevant_slugs": ["chips"]},
    {"query": "bitcoin speculation", "relevant_slugs": ["crypto"]},
    {"query": "monetary policy", "relevant_slugs": ["fed"]},
]
QVECS = np.array([[1, 0, 0], [0, 0, 1], [0, 0, 1]], dtype=np.float64)


def _report(**kw):
    return rc.compare_arms(QUERIES, SLUGS, DOCS, CORPUS, QVECS, model="m", **kw)


def test_report_scores_dense_bm25_and_hybrid_arms():
    report = _report()
    assert set(report["arms"]) == {"dense", "bm25", "hybrid"}
    for arm in report["arms"].values():
        assert {"mrr", "precision_at_1", "recall_at_5", "n_scored"} <= set(arm["retrieval"])
    assert report["model"] == "m"
    assert report["n_queries"] == 3


def test_arm_metrics_reflect_each_ranking():
    arms = _report()["arms"]
    # Dense only gets "fed" first; BM25 gets every query first.
    assert arms["dense"]["retrieval"]["precision_at_1"] == pytest.approx(1 / 3, abs=1e-3)
    assert arms["bm25"]["retrieval"]["mrr"] == 1.0


def test_non_baseline_arms_are_paired_against_dense():
    report = _report()
    assert report["baseline"] == "dense"
    assert "paired" not in report["arms"]["dense"]
    paired = report["arms"]["bm25"]["paired"]
    assert (paired["n"], paired["wins"], paired["losses"], paired["ties"]) == (3, 2, 0, 1)


def test_report_carries_per_query_first_relevant_ranks():
    rows = _report()["arms"]["dense"]["per_query"]
    assert [r["query"] for r in rows] == [q["query"] for q in QUERIES]
    assert rows[2]["first_relevant_rank"] == 1


def test_report_has_a_gated_verdict_not_just_an_argmax():
    report = _report()
    # 3 queries can never reach p <= 0.05 with a sign test, so nothing may be declared better.
    assert report["summary"]["verdict"] == "inconclusive"
    assert report["summary"]["best_mrr_arm"] in {"bm25", "hybrid"}


def test_hybrid_rrf_parameters_are_recorded():
    report = _report(rrf_k=10, weights=[1.0, 2.0])
    assert report["hybrid"] == {"rrf_k": 10, "weights": [1.0, 2.0]}


def test_mismatched_inputs_are_refused():
    with pytest.raises(ValueError):
        rc.compare_arms(QUERIES, SLUGS[:3], DOCS, CORPUS, QVECS, model="m")
    with pytest.raises(ValueError):
        rc.compare_arms(QUERIES, SLUGS, DOCS, CORPUS, QVECS[:2], model="m")


def test_document_text_is_title_then_body():
    assert rc.document_text({"title": "T", "body": "B"}) == "T\nB"
    assert rc.document_text({"body": "B"}) == "\nB"


def test_main_writes_a_report_with_an_injected_embedder(tmp_path, monkeypatch):
    articles = [{"slug": s, "title": d.split("\n")[0], "body": d.split("\n")[1]}
                for s, d in zip(SLUGS, DOCS)]
    qfile = tmp_path / "q.json"
    qfile.write_text(json.dumps({"queries": QUERIES}))
    out = tmp_path / "report.json"
    calls = []

    def fake_embed(model_id, texts):
        calls.append((model_id, len(texts)))
        return [[float(len(t) % 3), 1.0, 0.5] for t in texts]

    monkeypatch.setattr(rc, "load_articles", lambda: articles)
    rc.main(["--queries", str(qfile), "--out", str(out), "--model", "nomic-embed-text"],
            embed=fake_embed)
    report = json.loads(out.read_text())
    assert report["model"] == "nomic-embed-text"
    # The corpus and the queries were embedded with the same model, in one space.
    assert calls == [("nomic-embed-text", 4), ("nomic-embed-text", 3)]


def test_main_refuses_gold_slugs_missing_from_the_corpus(tmp_path, monkeypatch):
    qfile = tmp_path / "q.json"
    qfile.write_text(json.dumps({"queries": [{"query": "x", "relevant_slugs": ["nope"]}]}))
    monkeypatch.setattr(rc, "load_articles", lambda: [{"slug": "a", "title": "", "body": "b"}])
    assert rc.main(["--queries", str(qfile), "--out", str(tmp_path / "o.json")],
                   embed=lambda m, t: [[1.0]] * len(t)) == 2
    assert not (tmp_path / "o.json").exists()
