"""Is a retrieved article on the column's subject? (roadmap #45, evidence-pack quality)

The weekly column retrieves supporting passages with this week's headline. A headline is
about the news, not about his position, so retrieval also returns articles that merely share
the news's vocabulary. On 2026-12-20 a China-exports headline pulled in three oil and
inflation pieces, and the column drifted off China. The citation gate cannot catch that,
because every quote in it was genuine.

The test here is offline and needs no conductor. A position's claims name the articles they
came from, and the sbert article index already holds a vector for each one. The subject's
centroid is the mean of those vectors, **centred on the corpus mean** first. Raw cosine
rewards the direction every article shares, which made deep subjects match everything in
subject selection (2026-12-19). An article's relevance is its centred cosine to that
centroid.

Both vectors come from the same index file, so a substituted embedder (2026-12-25) cannot mix
vector spaces here. The only failure is an index that is missing or misaligned, and that
fails loud.
"""

import json
from collections.abc import Callable
from pathlib import Path

import numpy as np

from .semantic_search import EMBEDDINGS_PATH, METADATA_PATH

# Calibrated 2026-12-26 on the live index (186 sbert-mpnet-v2 vectors) and positions.json
# (107 subjects). Leave-one-out over every subject with >= 3 claim articles (240 held-out
# articles): recall on a subject's own articles is 0.86 at 0.10 and 0.81 at 0.15. All four
# off-topic pieces that drifted the 12-20 China column score below 0 against china-economy
# (-0.09 to -0.32). A dropped passage costs little, because the pack keeps his claims. A kept
# off-topic one bends the column. Re-measure the same way when the embedder or the index
# changes: hold out each claim article, build the centroid from the rest, and score it.
MIN_RELEVANCE = 0.10

Score = Callable[[str], float | None]


class IndexMisaligned(ValueError):
    """The index's vectors and slugs do not line up row for row."""


def load_index(
    vectors_path: Path = EMBEDDINGS_PATH, meta_path: Path = METADATA_PATH
) -> tuple[np.ndarray, list[str]]:
    """The article index as ``(vectors, slugs)``, row-aligned. Never calls the conductor."""
    if not (Path(vectors_path).exists() and Path(meta_path).exists()):
        raise FileNotFoundError(
            f"No article index at {vectors_path}. Build it with "
            "`python -m analysis semantic_search`."
        )
    vectors = np.load(vectors_path)
    meta = json.loads(Path(meta_path).read_text(encoding="utf-8"))
    slugs = [a.get("slug", "") for a in meta.get("articles") or []]
    if len(slugs) != len(vectors):
        raise IndexMisaligned(
            f"{vectors_path} has {len(vectors)} rows but {meta_path} lists {len(slugs)} "
            "articles. Rebuild the index."
        )
    return vectors, slugs


def _centred(vectors: np.ndarray) -> np.ndarray:
    centred = np.asarray(vectors, dtype=np.float64)
    centred = centred - centred.mean(axis=0)
    norms = np.linalg.norm(centred, axis=1, keepdims=True)
    return np.divide(centred, norms, out=np.zeros_like(centred), where=norms > 0)


def subject_relevance(position: dict, vectors, slugs: list[str]) -> Score:
    """A scorer ``slug -> centred cosine to the position's centroid``.

    It returns ``None`` for an article that is not in the index, and for every article when
    none of the position's claim articles is indexed. ``None`` means unproven, so the caller
    should drop the passage. Each claim article counts once, however many claims it holds.
    """
    if len(slugs) != len(vectors):
        raise IndexMisaligned(f"{len(vectors)} vectors but {len(slugs)} slugs")
    row = {slug: i for i, slug in enumerate(slugs)}
    unit = _centred(vectors)

    own = sorted({row[c["slug"]] for c in position.get("claims") or [] if c.get("slug") in row})
    centroid = unit[own].mean(axis=0) if own else None
    norm = float(np.linalg.norm(centroid)) if centroid is not None else 0.0

    def score(slug: str) -> float | None:
        if norm == 0.0 or slug not in row:
            return None
        return float(unit[row[slug]] @ centroid / norm)

    return score
