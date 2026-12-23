"""Psychoprofile map batches must fit the local model's context window.

The weekly log showed 37 of 38 map batches coming back as prose ("Based on the text
provided, here is a summary...") instead of the JSON array the prompt asks for. A fixed
5 articles per batch is ~15k tokens; Ollama silently drops the *oldest* tokens past its
window, and the oldest tokens were the instructions. These tests use a fake conductor
and touch no network.
"""

from analysis import psychoprofile


def _article(i: int, words: int) -> dict:
    return {
        "slug": f"a{i}",
        "title": f"Article {i}",
        "date": f"2024-01-{i % 28 + 1:02d}",
        "body": " ".join(["spectrum"] * words),
    }


def _estimate(text: str) -> int:
    return len(text) // 4


def test_batches_fit_budget():
    # ~1,200-word articles (~1.9k tokens each): five of them blow any sane budget.
    articles = [_article(i, 1200) for i in range(12)]
    batches = psychoprofile._map_batches(articles)
    assert sum(len(b) for b in batches) == len(articles)
    for batch in batches:
        prompt = psychoprofile._map_prompt(batch)
        assert _estimate(prompt) <= psychoprofile.PROMPT_TOKEN_BUDGET, (
            f"{len(batch)}-article batch is ~{_estimate(prompt)} tokens, "
            f"over the {psychoprofile.PROMPT_TOKEN_BUDGET} budget"
        )


def test_single_long_article_is_trimmed_to_fit():
    # One 6,000-word article alone is ~9k tokens: packing it alone is not enough.
    batches = psychoprofile._map_batches([_article(0, 6000)])
    assert len(batches) == 1
    prompt = psychoprofile._map_prompt(batches[0])
    assert _estimate(prompt) <= psychoprofile.PROMPT_TOKEN_BUDGET


def test_trimmed_articles_do_not_trip_the_oversize_warning(caplog):
    # Trimming is the intended handling of a long article, not an anomaly to warn about.
    import logging

    with caplog.at_level(logging.WARNING, logger="digital-dad.analysis"):
        batches = psychoprofile._map_batches([_article(i, 6000) for i in range(3)])
    assert len(batches) == 3
    assert not [r for r in caplog.records if "budget" in r.getMessage()]


def test_task_and_schema_come_after_the_articles():
    batch = [_article(0, 300), _article(1, 300)]
    prompt = psychoprofile._map_prompt(batch)
    last_article = prompt.rindex("Article 1")
    for key in ("JSON array", '"emotional_register"', '"rhetorical_devices"'):
        assert prompt.rindex(key) > last_article, f"{key} must be restated after the material"


# ---------------------------------------------------------------------------
# run() with a fake conductor
# ---------------------------------------------------------------------------

GOOD = (
    "Here is the analysis:\n```json\n"
    '[{"title": "T", "concerns": "c", "argumentative_style": "s", '
    '"rhetorical_devices": "r", "values": "v", "emotional_register": "e"}]\n```'
)
PROSE = "Based on the text provided, here is a summary of the article."


def _run(monkeypatch, tmp_path, reply_for, articles):
    """Drive psychoprofile.run offline. ``reply_for(prompt)`` answers map calls."""
    calls = {"map": [], "reduce": []}

    def fake_call(_client, prompt, max_tokens, tier):
        if "PER-ARTICLE ANALYSES" in prompt:
            calls["reduce"].append(prompt)
            return "Profile. Curiosity: 8", 10, 10, "fake-model"
        calls["map"].append(prompt)
        return reply_for(prompt), 10, 10, "fake-model"

    monkeypatch.setattr(psychoprofile, "_get_conductor_client", lambda: None)
    monkeypatch.setattr(psychoprofile, "_call_conductor", fake_call)
    monkeypatch.setattr(psychoprofile, "save_analysis", lambda name, data: tmp_path / name)
    monkeypatch.setattr(psychoprofile, "ANALYSIS_DIR", tmp_path)
    monkeypatch.setattr(psychoprofile, "RUNS_LOG", tmp_path / "runs.jsonl")
    monkeypatch.setattr(psychoprofile, "MAP_CACHE_PATH", tmp_path / "map_cache.jsonl")
    result = psychoprofile.run(articles=articles)
    return result, calls


def test_fenced_reply_is_parsed_not_stored_raw(monkeypatch, tmp_path):
    result, _ = _run(monkeypatch, tmp_path, lambda p: GOOD, [_article(0, 200)])
    assert result["per_article_analyses"] == [
        {"title": "T", "concerns": "c", "argumentative_style": "s",
         "rhetorical_devices": "r", "values": "v", "emotional_register": "e"}
    ]
    assert result["failed_batches"] == []


def test_unparsed_batch_never_reaches_analyses_or_reduce(monkeypatch, tmp_path):
    articles = [_article(i, 200) for i in range(3)]
    result, calls = _run(monkeypatch, tmp_path, lambda p: PROSE, articles)
    assert result["per_article_analyses"] == []
    assert all("raw" not in a for a in result["per_article_analyses"])
    assert PROSE not in calls["reduce"][0]
    failed_slugs = sorted(s for f in result["failed_batches"] for s in f["slugs"])
    assert failed_slugs == ["a0", "a1", "a2"]
    assert all(f["reply_head"].startswith("Based on the text") for f in result["failed_batches"])


def test_failed_batch_is_retried_once_at_half_size(monkeypatch, tmp_path):
    # Multi-article prompts fail; single-article prompts parse. The retry rescues all.
    articles = [_article(i, 200) for i in range(2)]

    def reply_for(prompt):
        return PROSE if "Article 0" in prompt and "Article 1" in prompt else GOOD

    result, calls = _run(monkeypatch, tmp_path, reply_for, articles)
    assert len(calls["map"]) == 3  # the pair, then each half
    assert len(result["per_article_analyses"]) == 2
    assert result["failed_batches"] == []


def test_single_article_batch_is_retried_once_then_recorded(monkeypatch, tmp_path):
    result, calls = _run(monkeypatch, tmp_path, lambda p: PROSE, [_article(0, 200)])
    assert len(calls["map"]) == 2
    assert [f["slugs"] for f in result["failed_batches"]] == [["a0"]]


def test_logs_parsed_summary(monkeypatch, tmp_path, caplog):
    import logging

    with caplog.at_level(logging.INFO, logger="digital-dad.analysis"):
        _run(monkeypatch, tmp_path, lambda p: GOOD, [_article(0, 200)])
    assert any("parsed 1/1 batches" in r.getMessage() for r in caplog.records)
