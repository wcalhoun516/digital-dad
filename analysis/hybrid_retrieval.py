"""Hybrid lexical + dense retrieval: BM25 fused with cosine by reciprocal rank (roadmap #56).

Dense retrieval (``semantic_search``, pinned ``sbert-mpnet-v2``) reads an article's first
~2k words through an encoder with a ~512-token window, so a proper noun that only appears
deep in the body, or a rare term like "gamma swarm", can be invisible to it. BM25 sees every
word but no synonyms. Reciprocal-rank fusion (Cormack et al., 2009) combines the two
*rankings*, so neither score scale has to be calibrated against the other.

Everything here is pure and offline (stdlib + numpy, no new dependency). Whether the fusion
actually beats dense-only on this corpus is measured by ``analysis.retrieval_compare``, not
asserted here.
"""

from __future__ import annotations

import math
import re
from collections import Counter

import numpy as np

# Defaults from the BM25 literature (Robertson & Zaragoza); RRF's k=60 is Cormack's.
DEFAULT_K1 = 1.5
DEFAULT_B = 0.75
DEFAULT_RRF_K = 60

_TOKEN_RE = re.compile(r"[a-z0-9]+")

# A small English stopword list. Query words like "what", "does" and "really" carry no
# topic, and in BM25 they would only add noise from their (low but non-zero) idf.
_STOPWORDS = frozenset(
    """
    a about above after again against all also am an and any are as at be because been
    before being below between both but by can could did do does doing down during each
    few for from further had has have having he her here hers him his how i if in into is
    it its itself just me more most my no nor not now of off on once only or other our
    ours out over own really same she should so some such than that the their theirs them
    then there these they this those through to too under until up very was we were what
    when where which while who whom why will with would you your yours
    """.split()
)


def tokenize(text: str) -> list[str]:
    """Lower-case word tokens with stopwords and one-character tokens dropped.

    Apostrophes split a word (``fed's`` → ``fed`` + ``s``), and the lone ``s`` is dropped
    as a one-character token, so possessives index under their stem. Curly and straight
    apostrophes behave the same because both are non-alphanumeric.
    """
    return [
        t for t in _TOKEN_RE.findall((text or "").lower())
        if len(t) > 1 and t not in _STOPWORDS
    ]


class BM25Index:
    """Okapi BM25 over a fixed list of documents (index ``i`` = ``docs[i]``).

    idf is the non-negative Lucene form ``log(1 + (N - df + 0.5) / (df + 0.5))``, so a term
    found in every document still scores slightly above zero rather than below it.
    """

    def __init__(self, docs: list[str], k1: float = DEFAULT_K1, b: float = DEFAULT_B):
        if not docs:
            raise ValueError("BM25Index needs at least one document")
        self.k1 = k1
        self.b = b
        self._tfs = [Counter(tokenize(d)) for d in docs]
        self._lengths = np.array([sum(tf.values()) for tf in self._tfs], dtype=np.float64)
        self._n = len(docs)
        self._avgdl = float(self._lengths.mean()) or 1.0
        df: Counter = Counter()
        for tf in self._tfs:
            df.update(tf.keys())
        self._df = df
        # term → [(doc index, tf)] so a query only touches the documents that contain it.
        postings: dict[str, list[tuple[int, int]]] = {}
        for i, tf in enumerate(self._tfs):
            for term, count in tf.items():
                postings.setdefault(term, []).append((i, count))
        self._postings = postings

    def __len__(self) -> int:
        return self._n

    def idf(self, term: str) -> float:
        df = self._df.get(term, 0)
        return math.log(1 + (self._n - df + 0.5) / (df + 0.5))

    def scores(self, query: str) -> np.ndarray:
        """BM25 score of every document for *query* (0.0 where no query term occurs)."""
        out = np.zeros(self._n, dtype=np.float64)
        norm = self.k1 * (1 - self.b + self.b * self._lengths / self._avgdl)
        for term in set(tokenize(query)):
            postings = self._postings.get(term)
            if not postings:
                continue
            idf = self.idf(term)
            for i, tf in postings:
                out[i] += idf * tf * (self.k1 + 1) / (tf + norm[i])
        return out

    def rank(self, query: str) -> list[int]:
        """Document indices by descending score; ties keep document order."""
        return [int(i) for i in np.argsort(-self.scores(query), kind="stable")]

    def matching(self, query: str) -> list[int]:
        """Like :meth:`rank`, but only documents that contain at least one query term."""
        s = self.scores(query)
        return [int(i) for i in np.argsort(-s, kind="stable") if s[i] > 0]


def rrf_fuse(
    rankings: list[list[str]],
    k: float = DEFAULT_RRF_K,
    weights: list[float] | None = None,
) -> list[str]:
    """Reciprocal-rank fusion: ``score(d) = Σ_lists w / (k + rank_d)``, rank 1-based.

    An item missing from a list contributes nothing for it. A duplicate within one list
    counts once, at its best rank. Ties keep first-seen order (the first list, then the
    next), so dense-first callers get the dense order back when the lexical side is silent.
    """
    if k < 0:
        raise ValueError("rrf k must be >= 0")
    if weights is None:
        weights = [1.0] * len(rankings)
    if len(weights) != len(rankings):
        raise ValueError("rrf weights must match the number of rankings")
    scores: dict[str, float] = {}
    first_seen: dict[str, int] = {}
    for ranking, w in zip(rankings, weights):
        seen: set[str] = set()
        for rank, item in enumerate(ranking, 1):
            if item in seen:
                continue
            seen.add(item)
            first_seen.setdefault(item, len(first_seen))
            scores[item] = scores.get(item, 0.0) + w / (k + rank)
    return sorted(scores, key=lambda item: (-scores[item], first_seen[item]))


def dense_rank(query_vec: np.ndarray, corpus: np.ndarray, slugs: list[str]) -> list[str]:
    """Slugs by descending cosine similarity (stable on ties)."""
    corpus = np.asarray(corpus, dtype=np.float64)
    q = np.asarray(query_vec, dtype=np.float64)
    sims = (corpus @ q) / (np.linalg.norm(corpus, axis=1) * np.linalg.norm(q) + 1e-10)
    return [slugs[i] for i in np.argsort(-sims, kind="stable")]


def hybrid_rank(
    query: str,
    query_vec: np.ndarray,
    corpus: np.ndarray,
    slugs: list[str],
    index: BM25Index,
    k: float = DEFAULT_RRF_K,
    weights: list[float] | None = None,
) -> list[str]:
    """Every slug, ranked by RRF of the dense cosine order and the BM25 matches.

    ``corpus[i]``, ``slugs[i]`` and ``index`` document ``i`` must be the same article.
    """
    if not (len(slugs) == len(index) == len(corpus)):
        raise ValueError(
            f"hybrid_rank: {len(slugs)} slugs, {len(corpus)} vectors and a "
            f"{len(index)}-document BM25 index must describe the same articles"
        )
    dense = dense_rank(query_vec, corpus, slugs)
    lexical = [slugs[i] for i in index.matching(query)]
    return rrf_fuse([dense, lexical], k=k, weights=weights)
