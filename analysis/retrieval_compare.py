"""Offline retrieval comparison: dense vs BM25 vs hybrid (RRF) on the gold set (roadmap #56).

Every arm ranks the whole corpus for each query in ``eval/embedding_queries.json``, and
each non-dense arm is paired against dense with ``embedding_compare``'s sign test. The
verdict is that harness's gated one, so a small gold set can't crown an argmax winner.

The corpus and the queries are embedded **fresh, in one run, with one model** (``--model``,
default the pinned ``sbert-mpnet-v2``). The stored index is not reused: on 2026-12-25 the
conductor was serving ``nomic-embed-text`` for sbert requests, so a stored sbert index
against live queries measured two vector spaces, not retrieval. The live embed seam
refuses a substituted model (``EmbedderMismatch``).

    make retrieval-compare                           # pinned model
    make retrieval-compare ARGS="--model nomic-embed-text"
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable

import numpy as np

from . import embedding_compare as ec
from .hybrid_retrieval import DEFAULT_RRF_K, BM25Index, dense_rank, hybrid_rank
from .semantic_search import EMBED_MODEL
from .utils import DATA_DIR, load_articles

REPORT_PATH = DATA_DIR / "analysis" / "retrieval_compare.json"
BASELINE_ARM = "dense"

Embed = Callable[[str, list[str]], list[list[float]]]


def document_text(article: dict) -> str:
    """BM25's view of an article: its title, then its whole body.

    The dense index embeds only the first ~2k words of the body (no title), so the title
    and the tail of a long article are where the lexical arm can add something.
    """
    return f"{article.get('title') or ''}\n{article.get('body') or ''}"


def compare_arms(
    queries: list[dict],
    slugs: list[str],
    docs: list[str],
    corpus_vecs,
    query_vecs,
    *,
    model: str,
    rrf_k: float = DEFAULT_RRF_K,
    weights: list[float] | None = None,
) -> dict:
    """Score the three arms over *queries* and pair each against dense (pure)."""
    corpus_vecs = np.asarray(corpus_vecs, dtype=np.float64)
    query_vecs = np.asarray(query_vecs, dtype=np.float64)
    if not (len(slugs) == len(docs) == len(corpus_vecs)):
        raise ValueError("slugs, docs and corpus vectors must describe the same articles")
    if len(query_vecs) != len(queries):
        raise ValueError("one query vector per query is required")

    index = BM25Index(docs)
    texts = [q["query"] for q in queries]
    rankings = {
        "dense": [dense_rank(v, corpus_vecs, slugs) for v in query_vecs],
        "bm25": [[slugs[i] for i in index.rank(t)] for t in texts],
        "hybrid": [
            hybrid_rank(t, v, corpus_vecs, slugs, index, k=rrf_k, weights=weights)
            for t, v in zip(texts, query_vecs)
        ],
    }
    relevants = [set(q.get("relevant_slugs") or []) for q in queries]
    rr = {
        arm: [ec.reciprocal_rank(r, rel) for r, rel in zip(ranked, relevants)]
        for arm, ranked in rankings.items()
    }
    arms: dict = {}
    for arm, ranked in rankings.items():
        arms[arm] = {
            "retrieval": ec.retrieval_metrics(ranked, relevants),
            "per_query": ec.per_query_metrics(ranked, relevants, queries),
        }
        if arm != BASELINE_ARM:
            arms[arm]["paired"] = ec.paired_comparison(rr[arm], rr[BASELINE_ARM])

    records = [{"model": arm, **body} for arm, body in arms.items()]
    agg = ec.aggregate(records, baseline=BASELINE_ARM)
    return {
        "model": model,
        "n_queries": len(queries),
        "n_articles": len(slugs),
        "baseline": BASELINE_ARM,
        "hybrid": {"rrf_k": rrf_k, "weights": weights or [1.0, 1.0]},
        "gold_set_power": ec.gold_set_power(len(queries)),
        "arms": arms,
        "summary": {
            "best_mrr_arm": agg["best_mrr_model"],
            "best_mrr": agg["best_mrr"],
            "verdict": agg["verdict"],
            "verdict_reason": agg["verdict_reason"],
        },
    }


def main(argv: list[str] | None = None, *, embed: Embed | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--model", default=EMBED_MODEL, help="embedder for corpus and queries")
    parser.add_argument("--queries", type=Path, default=ec.QUERIES_PATH)
    parser.add_argument("--out", type=Path, default=REPORT_PATH)
    parser.add_argument("--rrf-k", type=float, default=DEFAULT_RRF_K)
    parser.add_argument("--weights", type=float, nargs=2, metavar=("DENSE", "BM25"))
    args = parser.parse_args(argv)

    articles = load_articles()
    slugs = [a.get("slug") for a in articles]
    queries = ec.load_queries(args.queries)
    problems = ec.validate_queries(queries, set(slugs))
    if problems:
        for p in problems:
            print(f"retrieval-compare: {p}", file=sys.stderr)
        return 2

    embed = embed or ec._live_embed()
    # The same ~2k-word body prefix the production index embeds.
    corpus_vecs = embed(args.model, [c["text"] for c in ec._corpus_from_articles(articles)])
    query_vecs = embed(args.model, [q["query"] for q in queries])
    report = compare_arms(
        queries, slugs, [document_text(a) for a in articles], corpus_vecs, query_vecs,
        model=args.model, rrf_k=args.rrf_k, weights=list(args.weights) if args.weights else None,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n")

    print(f"retrieval-compare: {report['n_queries']} gold queries, "
          f"{report['n_articles']} articles, embedder {args.model}")
    for arm, body in report["arms"].items():
        m, p = body["retrieval"], body.get("paired")
        vs = f"  vs dense W/L/T {p['wins']}/{p['losses']}/{p['ties']} p={p['sign_test_p']}" if p else ""
        print(f"  {arm:7s} P@1={m['precision_at_1']:.3f} R@5={m['recall_at_5']:.3f} "
              f"MRR={m['mrr']:.3f}{vs}")
    print(f"  verdict: {report['summary']['verdict']} ({report['summary']['verdict_reason']})")
    print(f"  report → {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
