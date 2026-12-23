"""The psychoprofile map phase caches each article's parsed analysis (roadmap #68).

The 12-06 weekly spent 6.1 h re-mapping 38 batches for a corpus that had grown by a few
articles. With the cache, an unchanged article costs nothing and a new one costs one small
batch, wherever it falls in the date order. These tests drive ``run`` with a fake conductor
and touch no network.
"""

import json
import re

import pytest

from analysis import psychoprofile


def _article(i: int, words: int = 200, date: str | None = None) -> dict:
    return {
        "slug": f"a{i}",
        "title": f"Article {i}",
        "date": date or f"2024-01-{i % 28 + 1:02d}",
        "body": " ".join(["spectrum"] * words),
    }


def _titles_in(prompt: str) -> list[str]:
    return re.findall(r"^### (Article \d+) \(", prompt, flags=re.MULTILINE)


def _analysis(title: str) -> dict:
    return {"title": title, "concerns": f"c-{title}", "argumentative_style": "s",
            "rhetorical_devices": "r", "values": "v", "emotional_register": "e"}


def faithful(prompt: str) -> str:
    """A model that answers with one object per article, in order."""
    return "```json\n" + json.dumps([_analysis(t) for t in _titles_in(prompt)]) + "\n```"


class Harness:
    """Runs ``psychoprofile.run`` repeatedly against one cache file in ``tmp_path``."""

    def __init__(self, monkeypatch, tmp_path):
        self.tmp_path = tmp_path
        self.cache_path = tmp_path / "psychoprofile_map_cache.jsonl"
        self.map_calls: list[str] = []
        self.reply_for = faithful
        self.model = "fake-model"

        def fake_call(_client, prompt, max_tokens, tier):
            if "PER-ARTICLE ANALYSES" in prompt:
                return "Profile. Curiosity: 8", 10, 10, self.model
            self.map_calls.append(prompt)
            return self.reply_for(prompt), 10, 10, self.model

        monkeypatch.setattr(psychoprofile, "_get_conductor_client", lambda: None)
        monkeypatch.setattr(psychoprofile, "_call_conductor", fake_call)
        monkeypatch.setattr(psychoprofile, "save_analysis", lambda name, data: tmp_path / name)
        monkeypatch.setattr(psychoprofile, "ANALYSIS_DIR", tmp_path)
        monkeypatch.setattr(psychoprofile, "RUNS_LOG", tmp_path / "runs.jsonl")
        monkeypatch.setattr(psychoprofile, "MAP_CACHE_PATH", self.cache_path)

    def run(self, articles, **kwargs):
        self.map_calls = []
        return psychoprofile.run(articles=articles, **kwargs)


@pytest.fixture
def h(monkeypatch, tmp_path):
    return Harness(monkeypatch, tmp_path)


def test_unchanged_corpus_makes_no_map_calls(h):
    articles = [_article(i) for i in range(4)]
    first = h.run(articles)
    assert h.map_calls
    second = h.run(articles)
    assert h.map_calls == []
    assert second["per_article_analyses"] == first["per_article_analyses"]


def test_one_new_article_costs_one_batch_of_one_even_mid_corpus(h):
    articles = [_article(i, date=f"2024-01-{i * 2 + 1:02d}") for i in range(6)]
    h.run(articles)
    # Dated between existing articles, so a position-based batch cache would shift every
    # batch after it.
    new = _article(99, date="2024-01-04")
    grown = sorted(articles + [new], key=lambda a: a["date"])
    h.run(grown)
    assert len(h.map_calls) == 1
    assert _titles_in(h.map_calls[0]) == ["Article 99"]


def test_analyses_keep_corpus_order_across_cached_and_new(h):
    articles = [_article(i, date=f"2024-01-{i * 2 + 1:02d}") for i in range(3)]
    h.run(articles)
    grown = sorted(articles + [_article(99, date="2024-01-02")], key=lambda a: a["date"])
    result = h.run(grown)
    assert [a["title"] for a in result["per_article_analyses"]] == [
        "Article 0", "Article 99", "Article 1", "Article 2"
    ]


def test_edited_article_is_mapped_again(h):
    articles = [_article(i) for i in range(3)]
    h.run(articles)
    articles[1] = {**articles[1], "body": articles[1]["body"] + " revised"}
    h.run(articles)
    assert [_titles_in(p) for p in h.map_calls] == [["Article 1"]]


def test_changed_map_prompt_misses_the_cache(h, monkeypatch):
    articles = [_article(i) for i in range(2)]
    h.run(articles)
    monkeypatch.setattr(psychoprofile, "MAP_TASK", psychoprofile.MAP_TASK + "\nBe brief.")
    h.run(articles)
    assert sorted(t for p in h.map_calls for t in _titles_in(p)) == ["Article 0", "Article 1"]


def test_another_subject_misses_the_cache(h, monkeypatch):
    # The header names the subject; one subject's analyses must never serve another's.
    articles = [_article(0)]
    h.run(articles)
    monkeypatch.setattr(psychoprofile, "MAP_HEADER", "You are analyzing someone else.\n")
    h.run(articles)
    assert [_titles_in(p) for p in h.map_calls] == [["Article 0"]]


def test_unattributable_reply_keeps_its_place_in_corpus_order(h):
    cached = [_article(1, date="2024-01-03"), _article(2, date="2024-01-05")]
    h.run(cached)
    new = [_article(0, date="2024-01-01"), _article(5, date="2024-01-02")]
    h.reply_for = lambda p: json.dumps([_analysis("merged")])
    result = h.run(sorted(cached + new, key=lambda a: a["date"]))
    assert [a["title"] for a in result["per_article_analyses"]] == [
        "merged", "Article 1", "Article 2"
    ]


def test_failed_batch_is_not_cached(h):
    h.reply_for = lambda p: "Based on the text provided, here is a summary."
    h.run([_article(0)])
    h.reply_for = faithful
    h.run([_article(0)])
    assert [_titles_in(p) for p in h.map_calls] == [["Article 0"]]


def test_reply_with_wrong_object_count_is_used_but_not_cached(h):
    # Two articles, one object back: the analysis is real but can't be pinned to an article.
    h.reply_for = lambda p: json.dumps([_analysis("merged")])
    articles = [_article(0), _article(1)]
    result = h.run(articles)
    assert [a["title"] for a in result["per_article_analyses"]] == ["merged"]
    h.reply_for = faithful
    h.run(articles)
    assert sorted(t for p in h.map_calls for t in _titles_in(p)) == ["Article 0", "Article 1"]


def _mapped_again(h, articles) -> list[str]:
    h.reply_for = faithful
    h.model = "fake-model"
    h.run(articles)
    return sorted(t for p in h.map_calls for t in _titles_in(p))


def test_reply_without_the_schema_keys_is_not_cached(h):
    # A bare object's nested list parses as "one dict": right count, wrong thing.
    h.reply_for = lambda p: json.dumps([{"name": "irony", "example": "..."}])
    h.run([_article(0)])
    assert _mapped_again(h, [_article(0)]) == ["Article 0"]


def test_reply_with_the_right_title_but_missing_keys_is_not_cached(h):
    h.reply_for = lambda p: json.dumps([{"title": "Article 0", "concerns": "c"}])
    h.run([_article(0)])
    assert _mapped_again(h, [_article(0)]) == ["Article 0"]


def test_reply_with_an_extra_object_loses_nothing_and_caches_nothing(h):
    h.reply_for = lambda p: json.dumps([_analysis("Article 0"), _analysis("Article 0, again")])
    result = h.run([_article(0)])
    assert [a["title"] for a in result["per_article_analyses"]] == [
        "Article 0", "Article 0, again"
    ]
    assert _mapped_again(h, [_article(0)]) == ["Article 0"]


def test_reordered_reply_is_not_cached(h):
    articles = [_article(0), _article(1)]
    h.reply_for = lambda p: json.dumps([_analysis(t) for t in reversed(_titles_in(p))])
    h.run(articles)
    assert _mapped_again(h, articles) == ["Article 0", "Article 1"]


def test_title_echoed_with_its_date_still_caches(h):
    # gemma4 echoes the block heading, "Title (date)", as the title (live smoke 2026-12-23).
    h.reply_for = lambda p: json.dumps(
        [_analysis(m) for m in re.findall(r"^### (.+)$", p, flags=re.MULTILINE)]
    )
    h.run([_article(0)])
    assert _mapped_again(h, [_article(0)]) == []


def test_fallback_model_reply_is_used_but_not_cached(h):
    # The T2 fallback keeps only a prompt's tail (architecture.md, context-safe batches).
    h.model = "gemma4:e4b"
    result = h.run([_article(0)])
    assert len(result["per_article_analyses"]) == 1
    assert not h.cache_path.exists() or h.cache_path.read_text() == ""
    assert _mapped_again(h, [_article(0)]) == ["Article 0"]


def test_entry_from_an_uncached_model_is_a_miss(h, monkeypatch):
    h.model = "model-a"
    h.run([_article(0)])
    monkeypatch.setattr(psychoprofile, "UNCACHED_MODELS", frozenset({"model-a"}))
    assert _mapped_again(h, [_article(0)]) == ["Article 0"]


def test_result_and_run_log_report_cache_hits(h):
    articles = [_article(i) for i in range(3)]
    h.run(articles[:2])
    result = h.run(articles)
    assert result["map_cache"] == {"hits": 2, "misses": 1}
    last = json.loads((h.tmp_path / "runs.jsonl").read_text().splitlines()[-1])
    assert (last["map_cache_hits"], last["map_cache_misses"]) == (2, 1)


def test_model_of_cached_analyses_is_reported(h):
    articles = [_article(0)]
    h.model = "model-a"
    h.run(articles)
    h.model = "model-b"
    result = h.run(articles)
    assert result["model"] == "model-a, model-b"


def test_dry_run_estimates_only_uncached_articles(h):
    # ~1,000 words each: every article fills a batch on its own.
    articles = [_article(i, words=1000) for i in range(3)]
    h.run(articles)
    estimate = h.run(articles + [_article(7, words=1000)], dry_run=True)
    assert psychoprofile.estimate_cost(articles)["num_batches"] == 3
    assert estimate["num_batches"] == 1
    assert estimate["map_cache_hits"] == 3
    assert h.map_calls == []


# ---------------------------------------------------------------------------
# MapCache on its own
# ---------------------------------------------------------------------------

def test_tier_is_part_of_the_key(tmp_path):
    path = tmp_path / "cache.jsonl"
    psychoprofile.MapCache(path, tier=2).put(_article(0), _analysis("Article 0"), "m")
    assert psychoprofile.MapCache(path, tier=2).get(_article(0)) is not None
    assert psychoprofile.MapCache(path, tier=3).get(_article(0)) is None


def test_torn_line_from_a_killed_run_is_skipped(tmp_path):
    path = tmp_path / "cache.jsonl"
    psychoprofile.MapCache(path, tier=2).put(_article(0), _analysis("Article 0"), "m")
    with open(path, "a") as f:
        f.write('{"key": "abc", "analy')
    cache = psychoprofile.MapCache(path, tier=2)
    assert cache.get(_article(0))["analysis"]["title"] == "Article 0"


def test_lines_of_the_wrong_shape_are_skipped(tmp_path):
    path = tmp_path / "cache.jsonl"
    good = psychoprofile.MapCache(path, tier=2)
    good.put(_article(0), _analysis("Article 0"), "m")
    k = good.key(_article(1))
    with open(path, "a") as f:
        for bad in ([1, 2], "text", {"key": k}, {"key": k, "analysis": "prose", "model": "m"},
                    {"key": 7, "analysis": {}, "model": "m"}):
            f.write(json.dumps(bad) + "\n")
    cache = psychoprofile.MapCache(path, tier=2)
    assert cache.get(_article(0)) is not None
    assert cache.get(_article(1)) is None


def test_entry_written_after_a_torn_line_survives(tmp_path):
    path = tmp_path / "cache.jsonl"
    path.write_text('{"key": "abc", "analy')
    psychoprofile.MapCache(path, tier=2).put(_article(0), _analysis("Article 0"), "m")
    assert psychoprofile.MapCache(path, tier=2).get(_article(0)) is not None


def test_slug_rename_still_hits(tmp_path):
    # The key is what the model was shown, not the manifest's name for it.
    path = tmp_path / "cache.jsonl"
    psychoprofile.MapCache(path, tier=2).put(_article(0), _analysis("Article 0"), "m")
    assert psychoprofile.MapCache(path, tier=2).get({**_article(0), "slug": "renamed"})
