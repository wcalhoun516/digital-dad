"""The pinned embedder must be the one that actually served the vectors.

On 2026-12-25 the conductor answered ``model="sbert-mpnet-v2"`` with ``nomic-embed-text``
(its embed fallback chain). Both are 768-d, so nothing failed: every live query was compared
against an sbert corpus index from another vector space, and retrieval was noise (gold-set
MRR 0.024). These tests pin the guard that turns that into a loud error.
"""

from types import SimpleNamespace

import pytest

from analysis import embedding_compare, semantic_search
from analysis.semantic_search import EMBED_MODEL, EmbedderMismatch, check_served_model


def _resp(model, n=2):
    data = [SimpleNamespace(index=i, embedding=[float(i), 1.0]) for i in reversed(range(n))]
    return SimpleNamespace(model=model, data=data)


class _FakeClient:
    def __init__(self, served):
        self.served = served
        self.calls = []
        self.embeddings = SimpleNamespace(create=self._create)

    def _create(self, model, input):
        self.calls.append(model)
        return _resp(self.served if self.served != "echo" else model, n=len(input))


def test_check_served_model_accepts_the_requested_model():
    check_served_model(_resp("sbert-mpnet-v2"), "sbert-mpnet-v2")


def test_check_served_model_refuses_a_fallback_embedder():
    with pytest.raises(EmbedderMismatch) as exc:
        check_served_model(_resp("nomic-embed-text"), "sbert-mpnet-v2")
    assert "nomic-embed-text" in str(exc.value)
    assert "sbert-mpnet-v2" in str(exc.value)


def test_check_served_model_refuses_a_response_that_names_no_model():
    # Fail closed: an unnamed embedder can't be shown to match the pinned index.
    with pytest.raises(EmbedderMismatch):
        check_served_model(SimpleNamespace(data=[]), "sbert-mpnet-v2")
    with pytest.raises(EmbedderMismatch):
        check_served_model(_resp(None), "sbert-mpnet-v2")


def test_embed_batch_returns_vectors_in_index_order_when_the_pinned_model_serves(monkeypatch):
    client = _FakeClient("echo")
    monkeypatch.setattr(semantic_search, "_get_client", lambda: client)
    assert semantic_search._embed_batch(["a", "b"]) == [[0.0, 1.0], [1.0, 1.0]]
    assert client.calls == [EMBED_MODEL]


def test_embed_batch_raises_when_the_conductor_falls_back(monkeypatch):
    monkeypatch.setattr(semantic_search, "_get_client", lambda: _FakeClient("nomic-embed-text"))
    with pytest.raises(EmbedderMismatch):
        semantic_search._embed_batch(["a"])


def test_embed_one_raises_when_the_conductor_falls_back(monkeypatch):
    monkeypatch.setattr(semantic_search, "_get_client", lambda: _FakeClient("nomic-embed-text"))
    with pytest.raises(EmbedderMismatch):
        semantic_search._embed_one("what does he think about tariffs")


def test_embedding_compare_live_embed_refuses_a_substituted_model(monkeypatch):
    # Otherwise a "sbert vs nomic" comparison silently scores nomic against itself.
    import openai

    monkeypatch.setattr(openai, "OpenAI", lambda **kw: _FakeClient("nomic-embed-text"))
    embed = embedding_compare._live_embed()
    with pytest.raises(EmbedderMismatch):
        embed("sbert-mpnet-v2", ["a"])


def test_embedding_compare_live_embed_passes_when_each_model_serves_itself(monkeypatch):
    import openai

    monkeypatch.setattr(openai, "OpenAI", lambda **kw: _FakeClient("echo"))
    embed = embedding_compare._live_embed()
    assert embed("nomic-embed-text", ["a", "b"]) == [[0.0, 1.0], [1.0, 1.0]]
