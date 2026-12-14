"""Prediction extraction and verdict replies are read tolerantly, and a reply that still
can't be read leaves a diagnosable trace (plan 2026-12-01 step 4). Fake client, no network.

The 12-06 weekly logged ~22 of 43 verdict batches as "response not valid JSON" and
discarded each reply, so nobody could tell whether the model ran out of tokens, wrapped
the array in a fence, or ignored the instructions.
"""

import logging

import pytest

from analysis import predictions


class _FakeClient:
    def __init__(self, reply, finish_reason="stop"):
        self.prompts = []
        self.chat = self
        self.completions = self
        self._reply = reply
        self._finish = finish_reason

    def create(self, **kwargs):
        self.prompts.append(kwargs["messages"][0]["content"])
        message = type("M", (), {"content": self._reply})
        choice = type("C", (), {"message": message, "finish_reason": self._finish})
        return type("R", (), {"choices": [choice]})


@pytest.fixture(autouse=True)
def no_manifest(monkeypatch):
    monkeypatch.setattr(predictions, "provenance_for_slugs", lambda slugs: [])


def _prediction(claim):
    return {"claim": claim, "article_slug": "s", "article_title": "T", "article_date": "2021-04-01",
            "prediction_date": "2021-04-01"}


VERDICTS = (
    '[{"claim": "Rates will rise", "verdict": "vindicated", '
    '"verdict_reasoning": "They did.", "verdict_confidence": "high"}]'
)


@pytest.mark.parametrize(
    "reply",
    [
        f"```json\n{VERDICTS}\n```",
        f"Here is my audit of the predictions [as requested]:\n\n{VERDICTS}\n\nLet me know!",
    ],
    ids=["fenced", "preambled"],
)
def test_wrapped_verdict_reply_yields_verdicts(reply):
    preds = [_prediction("Rates will rise")]
    predictions._run_verdicts(_FakeClient(reply), preds)
    assert preds[0]["llm_verdict"] == "vindicated"
    assert preds[0]["verdict_source"] == "llm"


def test_unparsed_verdict_reply_logs_finish_reason_and_reply_ends(caplog):
    reply = "Based on the predictions provided, " + "x" * 400 + " the end of a long ramble"
    preds = [_prediction("Rates will rise")]
    with caplog.at_level(logging.WARNING, logger="digital-dad.analysis"):
        predictions._run_verdicts(_FakeClient(reply, finish_reason="length"), preds)
    assert "llm_verdict" not in preds[0]
    messages = " ".join(r.getMessage() for r in caplog.records)
    assert "length" in messages
    assert "Based on the predictions provided" in messages
    assert "the end of a long ramble" in messages


def test_verdict_instructions_come_after_the_predictions():
    client = _FakeClient(VERDICTS)
    predictions._run_verdicts(client, [_prediction("Rates will rise")])
    prompt = client.prompts[0]
    material = prompt.index("Rates will rise")
    for key in ('"verdict_reasoning"', '"unfalsifiable"', "JSON array"):
        assert prompt.rindex(key) > material, f"{key} must come after the material"


EXTRACTED = (
    '[{"claim": "Spectrum prices will fall", "context": "c", "prediction_date": "2021-04-01", '
    '"target_date_or_horizon": "2025", "confidence_language": "confident", "topic": "5G"}]'
)
ARTICLE = {"slug": "s", "title": "Spectrum", "date": "2021-04-01", "url": "u",
           "body": "The auction will flop. " * 50}


@pytest.mark.parametrize(
    "reply",
    [f"```json\n{EXTRACTED}\n```", f"Sure! Here are the predictions:\n{EXTRACTED}"],
    ids=["fenced", "preambled"],
)
def test_wrapped_extraction_reply_yields_predictions(reply):
    found = predictions._extract_predictions(_FakeClient(reply), ARTICLE)
    assert [p["claim"] for p in found] == ["Spectrum prices will fall"]
    assert found[0]["article_slug"] == "s"


def test_unparsed_extraction_reply_logs_and_returns_empty(caplog):
    with caplog.at_level(logging.WARNING, logger="digital-dad.analysis"):
        found = predictions._extract_predictions(_FakeClient("A summary of the article."), ARTICLE)
    assert found == []
    assert any("A summary of the article." in r.getMessage() for r in caplog.records)


def test_extraction_instructions_come_after_the_article():
    client = _FakeClient(EXTRACTED)
    predictions._extract_predictions(client, ARTICLE)
    prompt = client.prompts[0]
    body_end = prompt.rindex("The auction will flop.")
    for key in ('"target_date_or_horizon"', "Return ONLY a JSON array"):
        assert prompt.rindex(key) > body_end, f"{key} must come after the article"


def test_call_still_returns_text_only():
    # rag_eval, voice_eval and verdict_backfill import _call and expect a str.
    assert predictions._call(_FakeClient("ok"), "prompt") == "ok"
