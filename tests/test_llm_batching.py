"""Pure helpers for sending local-LLM batches that fit, and reading replies that don't
arrive as clean JSON. No network."""

import logging

import pytest

from analysis.llm_batching import estimate_tokens, extract_json, pack


class TestEstimateTokens:
    def test_chars_over_four(self):
        assert estimate_tokens("x" * 400) == 100

    def test_empty(self):
        assert estimate_tokens("") == 0


class TestPack:
    def test_keeps_order_and_fills_greedily(self):
        batches = pack([1, 2, 3, 4, 5], budget=5, size_of=lambda n: n)
        assert batches == [[1, 2], [3], [4], [5]]

    def test_every_item_exactly_once(self):
        items = list(range(20))
        batches = pack(items, budget=10, size_of=lambda n: 3)
        assert [i for b in batches for i in b] == items
        assert all(len(b) == 3 for b in batches[:-1])

    def test_oversize_item_goes_alone_with_warning(self, caplog):
        with caplog.at_level(logging.WARNING, logger="digital-dad.analysis"):
            batches = pack([1, 50, 2], budget=10, size_of=lambda n: n)
        assert batches == [[1], [50], [2]]
        assert any("50" in r.getMessage() and "budget" in r.getMessage() for r in caplog.records)

    def test_empty(self):
        assert pack([], budget=10, size_of=len) == []

    def test_rejects_nonpositive_budget(self):
        with pytest.raises(ValueError):
            pack([1], budget=0, size_of=lambda n: n)


class TestExtractJsonArray:
    def test_clean(self):
        assert extract_json('[{"a": 1}]') == [{"a": 1}]

    def test_code_fence(self):
        reply = 'Sure!\n```json\n[{"a": 1}, {"a": 2}]\n```\nHope that helps.'
        assert extract_json(reply) == [{"a": 1}, {"a": 2}]

    def test_preamble_with_brackets(self):
        # A "[1]" footnote in the preamble must not be taken as the array.
        reply = 'Here is the analysis [1] you asked for:\n[{"title": "T", "values": ["x"]}]'
        assert extract_json(reply) == [{"title": "T", "values": ["x"]}]

    def test_cut_off_tail_salvages_complete_elements(self):
        reply = '[{"a": 1}, {"a": 2, "b": "has ] and } inside"}, {"a": 3, "b": "trunc'
        assert extract_json(reply) == [{"a": 1}, {"a": 2, "b": "has ] and } inside"}]

    def test_footnote_does_not_beat_a_cut_off_array(self):
        reply = 'Note [1]: [{"a": 1}, {"a": 2, "b": "trun'
        assert extract_json(reply) == [{"a": 1}]

    def test_cut_off_outer_array_beats_a_complete_nested_one(self):
        # Cut off by max_tokens: element A's nested list is complete, the outer array is
        # not. The answer is the outer array's complete elements, not A's devices.
        a = '{"title": "A", "rhetorical_devices": [{"d": 1}, {"d": 2}, {"d": 3}]}'
        b = '{"title": "B", "rhetorical_devices": []}'
        reply = f'[{a}, {b}, {{"title": "C", "rhetorical_devices": [{{"d": 4'
        assert [e["title"] for e in extract_json(reply)] == ["A", "B"]

    def test_cut_off_outer_array_of_verdicts_with_nested_list(self):
        first = '{"claim": "x", "verdict": "wrong", "events": [{"y": 1}, {"y": 2}]}'
        reply = f'[{first}, {{"claim": "z", "ver'
        assert extract_json(reply) == [
            {"claim": "x", "verdict": "wrong", "events": [{"y": 1}, {"y": 2}]}
        ]

    def test_cut_off_before_any_element_is_none(self):
        assert extract_json('[{"a": 1, "b": "trun') is None

    def test_garbage(self):
        assert extract_json("Based on the text provided, here is a summary.") is None

    def test_object_reply_is_not_an_array(self):
        assert extract_json('{"a": 1}') is None

    def test_none_and_empty(self):
        assert extract_json(None) is None
        assert extract_json("") is None


class TestExtractJsonObject:
    def test_fenced_object(self):
        assert extract_json('```\n{"verdict": "wrong"}\n```', kind="object") == {"verdict": "wrong"}

    def test_preambled_object(self):
        reply = 'My answer {draft}: {"verdict": "vindicated", "why": "{braces}"}'
        assert extract_json(reply, kind="object") == {"verdict": "vindicated", "why": "{braces}"}

    def test_garbage_object(self):
        assert extract_json("no json here", kind="object") is None

    def test_unknown_kind(self):
        with pytest.raises(ValueError):
            extract_json("[]", kind="list")
