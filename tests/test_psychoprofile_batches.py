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
