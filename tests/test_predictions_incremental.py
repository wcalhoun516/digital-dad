"""The verdict pass judges only the claims that need it (plan 2026-12-02, roadmap #65).

Before this, ``_run_verdicts`` re-judged all ~640 claims in 43 batches whenever the corpus
fingerprint moved, so a weekly run that added one article took 29–35 h. Fake client, no
network: it reads the claims out of each verdict prompt, records them, and answers them.
"""

import json
import logging
from datetime import date

import pytest

from analysis import predictions

TODAY = date(2026, 12, 15)


class _JudgingClient:
    """Answers every claim it is shown with ``verdict``; records each call's claims.

    ``garbage_when(claims) -> bool`` makes it reply with unparseable prose for that call.
    """

    def __init__(self, verdict="vindicated", garbage_when=None):
        self.calls: list[list[str]] = []
        self.chat = self
        self.completions = self
        self._verdict = verdict
        self._garbage_when = garbage_when or (lambda claims: False)

    def create(self, **kwargs):
        prompt = kwargs["messages"][0]["content"]
        block = prompt.split("PREDICTIONS TO AUDIT:\n", 1)[1].split("\n\n---\nTASK", 1)[0]
        claims = [c["claim"] for c in json.loads(block)]
        self.calls.append(claims)
        if self._garbage_when(claims):
            text = "I'm sorry, I can't audit these predictions without more context."
        else:
            text = json.dumps([
                {"claim": c, "verdict": self._verdict, "verdict_reasoning": "r",
                 "verdict_confidence": "high"} for c in claims
            ])
        message = type("M", (), {"content": text})
        choice = type("C", (), {"message": message, "finish_reason": "stop"})
        return type("R", (), {"choices": [choice]})

    @property
    def judged(self) -> list[str]:
        return [c for call in self.calls for c in call]


@pytest.fixture(autouse=True)
def no_manifest(monkeypatch):
    monkeypatch.setattr(predictions, "provenance_for_slugs", lambda slugs: [])


def _p(claim, **extra):
    return {"claim": claim, "article_slug": "s", "article_title": "T",
            "article_date": "2021-04-01", "prediction_date": "2021-04-01",
            "status": "pending", **extra}


def _settled(claim, verdict="wrong", at="2026-11-01"):
    return _p(claim, llm_verdict=verdict, llm_verdict_at=at, verdict_source="llm")


# --- selection -----------------------------------------------------------------------


def test_all_settled_claims_make_zero_calls():
    preds = [_settled(f"claim {i}", v) for i, v in
             enumerate(["wrong", "vindicated", "mixed", "unfalsifiable"] * 10)]
    client = _JudgingClient()
    predictions._run_verdicts(client, preds, today=TODAY)
    assert client.calls == []


def test_unjudged_claims_are_judged_and_stamped():
    preds = [_settled("old one"), _p("new one"), _p("new two")]
    client = _JudgingClient()
    predictions._run_verdicts(client, preds, today=TODAY)
    assert sorted(client.judged) == ["new one", "new two"]
    assert preds[1]["llm_verdict"] == "vindicated"
    assert preds[1]["llm_verdict_at"] == "2026-12-15"
    assert preds[0]["llm_verdict"] == "wrong"
    assert preds[0]["llm_verdict_at"] == "2026-11-01"


def test_pending_claims_are_rejudged_only_once_stale():
    days = predictions.REJUDGE_PENDING_DAYS
    stale = _settled("stale pending", "pending", at="2026-11-01")   # 44 days old
    fresh = _settled("fresh pending", "pending", at="2026-12-10")   # 5 days old
    assert days == 28
    client = _JudgingClient(verdict="wrong")
    predictions._run_verdicts(client, [stale, fresh], today=TODAY)
    assert client.judged == ["stale pending"]
    assert stale["llm_verdict"] == "wrong" and stale["llm_verdict_at"] == "2026-12-15"
    assert fresh["llm_verdict"] == "pending" and fresh["llm_verdict_at"] == "2026-12-10"


def test_pending_claim_exactly_at_the_cadence_is_rejudged():
    p = _settled("on the boundary", "pending", at="2026-11-17")   # 28 days old
    client = _JudgingClient()
    predictions._run_verdicts(client, [p], today=TODAY)
    assert client.judged == ["on the boundary"]


def test_legacy_verdict_without_stamp_counts_as_judged_today():
    # Every claim in today's predictions.json looks like this. Re-judging them all once
    # would be the very 30-hour run this change removes.
    legacy = [_p("legacy settled", llm_verdict="mixed"),
              _p("legacy pending", llm_verdict="pending")]
    client = _JudgingClient()
    predictions._run_verdicts(client, legacy, today=TODAY)
    assert client.calls == []
    assert all(p["llm_verdict_at"] == "2026-12-15" for p in legacy)


def test_needs_verdict_is_pure():
    p = _settled("x", "pending", at="2026-11-01")
    before = dict(p)
    assert predictions._needs_verdict(p, TODAY) is True
    assert p == before


def test_rejudge_all_judges_everything():
    preds = [_settled("a"), _settled("b", "pending", at="2026-12-14"), _p("c")]
    client = _JudgingClient(verdict="mixed")
    predictions._run_verdicts(client, preds, today=TODAY, rejudge_all=True)
    assert sorted(client.judged) == ["a", "b", "c"]
    assert all(p["llm_verdict"] == "mixed" for p in preds)


def test_human_and_evidence_verdicts_survive_byte_for_byte():
    human = {"verdict": "wrong", "note": "Dad conceded this in 2023.", "by": "family",
             "at": "2026-11-30"}
    evidence = {"verdict": "vindicated", "sources": ["https://example.org/x"]}
    p = _p("judged by a human", human_verdict=human, evidence_verdict=evidence)
    before = json.dumps(p["human_verdict"]), json.dumps(p["evidence_verdict"]), p["status"]
    predictions._run_verdicts(_JudgingClient(verdict="pending"), [p], today=TODAY,
                              rejudge_all=True)
    assert (json.dumps(p["human_verdict"]), json.dumps(p["evidence_verdict"]),
            p["status"]) == before


# --- split and retry -----------------------------------------------------------------


def test_garbage_batch_is_split_down_to_singles():
    preds = [_p(f"claim {i}") for i in range(4)]
    client = _JudgingClient(garbage_when=lambda claims: len(claims) > 1)
    predictions._run_verdicts(client, preds, today=TODAY)
    assert all(p.get("llm_verdict") == "vindicated" for p in preds)
    assert [len(c) for c in client.calls] == [4, 2, 1, 1, 2, 1, 1]


def test_single_claim_that_still_fails_stays_unjudged_and_is_counted(caplog):
    preds = [_p("poison"), _p("fine one"), _p("fine two")]
    client = _JudgingClient(garbage_when=lambda claims: "poison" in claims)
    with caplog.at_level(logging.INFO, logger="digital-dad.analysis"):
        predictions._run_verdicts(client, preds, today=TODAY)
    assert "llm_verdict" not in preds[0] and "llm_verdict_at" not in preds[0]
    assert preds[1]["llm_verdict"] == preds[2]["llm_verdict"] == "vindicated"
    assert ["poison"] in client.calls
    messages = [r.getMessage() for r in caplog.records]
    assert "verdicts: judged 2, carried 0, failed 1" in messages


def test_claims_missing_from_a_parsed_reply_are_retried():
    # A reply cut off by max_tokens parses (extract_json salvages the complete objects)
    # but answers only the first claims. The rest must not be silently dropped.
    class _Truncating(_JudgingClient):
        def create(self, **kwargs):
            prompt = kwargs["messages"][0]["content"]
            block = prompt.split("PREDICTIONS TO AUDIT:\n", 1)[1].split("\n\n---\nTASK", 1)[0]
            claims = [c["claim"] for c in json.loads(block)]
            self.calls.append(claims)
            answered = claims[:1]
            text = json.dumps([{"claim": c, "verdict": "wrong"} for c in answered])[:-1]
            message = type("M", (), {"content": text})
            choice = type("C", (), {"message": message, "finish_reason": "length"})
            return type("R", (), {"choices": [choice]})

    preds = [_p(f"claim {i}") for i in range(3)]
    client = _Truncating()
    predictions._run_verdicts(client, preds, today=TODAY)
    assert all(p.get("llm_verdict") == "wrong" for p in preds)
    # Only the unanswered tail is asked again; answered claims are not re-judged.
    assert client.calls == [["claim 0", "claim 1", "claim 2"], ["claim 1", "claim 2"], ["claim 2"]]


def test_summary_line_counts_carried(caplog):
    preds = [_settled("old"), _settled("older", "mixed"), _p("new")]
    with caplog.at_level(logging.INFO, logger="digital-dad.analysis"):
        predictions._run_verdicts(_JudgingClient(), preds, today=TODAY)
    assert "verdicts: judged 1, carried 2, failed 0" in [r.getMessage() for r in caplog.records]


# --- run(): the weekly path ------------------------------------------------------------


@pytest.fixture
def analysis_dir(tmp_path, monkeypatch):
    (tmp_path / "analysis").mkdir()
    monkeypatch.setattr(predictions, "DATA_DIR", tmp_path)

    def _save(filename, data):
        path = tmp_path / "analysis" / filename
        path.write_text(json.dumps(data))
        return path

    monkeypatch.setattr(predictions, "save_analysis", _save)
    return tmp_path / "analysis"


def _article(slug):
    return {"slug": slug, "title": slug, "date": "2024-01-01", "url": "u", "body": "words"}


def test_weekly_run_with_one_new_article_judges_only_its_claims(analysis_dir, monkeypatch):
    prior = [_p(f"old {i}", article_slug=f"a{i % 5}", llm_verdict="wrong") for i in range(40)]
    (analysis_dir / "predictions.json").write_text(json.dumps({"predictions": prior}))
    client = _JudgingClient()
    monkeypatch.setattr(predictions, "_get_client", lambda: client)
    monkeypatch.setattr(
        predictions, "_extract_predictions",
        lambda c, article, tier=2: [_p("brand new claim", article_slug=article["slug"])],
    )
    articles = [_article(f"a{i}") for i in range(5)] + [_article("fresh")]

    result = predictions.run(articles)

    assert client.judged == ["brand new claim"]
    saved = json.loads((analysis_dir / "predictions.json").read_text())
    assert saved["num_predictions"] == 41
    assert all(p["llm_verdict_at"] for p in saved["predictions"])
    assert result["predictions"][-1]["llm_verdict"] == "vindicated"


def test_run_rejudge_all_reaches_every_claim(analysis_dir, monkeypatch):
    prior = [_p(f"old {i}", llm_verdict="wrong", llm_verdict_at="2026-12-01")
             for i in range(3)]
    (analysis_dir / "predictions.json").write_text(json.dumps({"predictions": prior}))
    client = _JudgingClient()
    monkeypatch.setattr(predictions, "_get_client", lambda: client)
    predictions.run([_article("s")], rejudge_all=True)
    assert sorted(client.judged) == ["old 0", "old 1", "old 2"]


def test_cli_rejudge_all_flag(monkeypatch):
    seen = {}
    monkeypatch.setattr(predictions, "run", lambda **kw: seen.update(kw) or {})
    predictions.main(["--rejudge-all"])
    assert seen["rejudge_all"] is True
    predictions.main([])
    assert seen["rejudge_all"] is False


# --- matching a reply back to its claims ---------------------------------------------


class _EchoClient(_JudgingClient):
    """Answers every claim, but echoes each one through ``echo`` (a model's sloppy copy)."""

    def __init__(self, echo):
        super().__init__()
        self._echo = echo

    def create(self, **kwargs):
        prompt = kwargs["messages"][0]["content"]
        block = prompt.split("PREDICTIONS TO AUDIT:\n", 1)[1].split("\n\n---\nTASK", 1)[0]
        claims = [c["claim"] for c in json.loads(block)]
        self.calls.append(claims)
        text = json.dumps([{"claim": self._echo(c), "verdict": "mixed"} for c in claims])
        message = type("M", (), {"content": text})
        choice = type("C", (), {"message": message, "finish_reason": "stop"})
        return type("R", (), {"choices": [choice]})


def test_echo_differing_only_in_case_and_spacing_still_matches_in_one_call():
    # The corpus has glued words ("thefederal"); a model "fixes" them when it echoes.
    preds = [_p("Thefederal Reserve  will raise rates"), _p("Spectrum prices will FALL")]
    client = _EchoClient(lambda c: c.lower().replace("thefederal", "the federal"))
    predictions._run_verdicts(client, preds, today=TODAY)
    assert [p.get("llm_verdict") for p in preds] == ["mixed", "mixed"]
    assert len(client.calls) == 1


def test_single_claim_takes_the_lone_verdict_even_if_paraphrased():
    preds = [_p("Rates will rise by year end")]
    client = _EchoClient(lambda c: "He predicted rates would rise")
    predictions._run_verdicts(client, preds, today=TODAY)
    assert preds[0]["llm_verdict"] == "mixed"


def test_curly_quotes_echoed_as_straight_ones_still_match_in_one_call():
    # 14 of the 30 claims that never got a verdict contain curly quotes or dashes.
    claim = "The Fed\u2019s \u201ctransitory\u201d inflation call \u2014 wrong by 2023"
    preds = [_p(claim), _p("Plain ASCII claim")]
    client = _EchoClient(lambda c: c.replace("\u2019", "'").replace("\u201c", '"')
                         .replace("\u201d", '"').replace("\u2014", "-"))
    predictions._run_verdicts(client, preds, today=TODAY)
    assert [p.get("llm_verdict") for p in preds] == ["mixed", "mixed"]
    assert len(client.calls) == 1


def test_prompt_sends_claims_unescaped():
    preds = [_p("The Fed\u2019s call")]
    seen = []

    class _Peek(_JudgingClient):
        def create(self, **kwargs):
            seen.append(kwargs["messages"][0]["content"])
            return super().create(**kwargs)

    predictions._run_verdicts(_Peek(), preds, today=TODAY)
    assert "Fed\u2019s" in seen[0] and "\\u2019" not in seen[0]


def test_single_claim_answered_with_a_bare_object_is_judged():
    class _Bare(_JudgingClient):
        def create(self, **kwargs):
            reply = super().create(**kwargs)
            arr = json.loads(reply.choices[0].message.content)
            if len(arr) == 1:
                reply.choices[0].message.content = json.dumps(arr[0])
            return reply

    preds = [_p("Rates will rise")]
    predictions._run_verdicts(_Bare(), preds, today=TODAY)
    assert preds[0]["llm_verdict"] == "vindicated"


def test_conductor_error_fails_that_batch_only_and_keeps_the_rest(monkeypatch, caplog):
    monkeypatch.setattr(predictions.time, "sleep", lambda s: None)

    class _Flaky(_JudgingClient):
        def create(self, **kwargs):
            reply = super().create(**kwargs)
            if "doomed" in self.calls[-1]:
                raise ConnectionError("conductor down")
            return reply

    batch = predictions.VERDICT_BATCH_SIZE
    preds = [_p(f"ok {i}") for i in range(batch)] + [_p("doomed"), _p("also lost")]
    client = _Flaky()
    with caplog.at_level(logging.INFO, logger="digital-dad.analysis"):
        predictions._run_verdicts(client, preds, today=TODAY)   # must not raise
    assert all(p.get("llm_verdict") for p in preds[:batch])
    assert "llm_verdict" not in preds[-1] and "llm_verdict" not in preds[-2]
    # An outage is not a parse failure: no split-and-retry storm against a dead conductor.
    assert sum(1 for c in client.calls if "doomed" in c) == 3   # _call's own 3 attempts
    assert "verdicts: judged 15, carried 0, failed 2" in [r.getMessage() for r in caplog.records]


@pytest.mark.parametrize("stamp", ["2026-11-01T00:00:00+00:00", "2026-11-01 09:30"])
def test_datetime_stamp_is_read_by_its_date(stamp):
    p = _settled("x", "pending", at=stamp)
    assert predictions._needs_verdict(p, TODAY) is True
    p["llm_verdict_at"] = stamp.replace("2026-11-01", "2026-12-10")
    assert predictions._needs_verdict(p, TODAY) is False


@pytest.mark.parametrize("stamp", ["last week", 20261101, ["2026-11-01"]])
def test_unreadable_stamp_on_a_pending_claim_counts_as_stale(stamp):
    p = _settled("x", "pending", at=stamp)
    assert predictions._needs_verdict(p, TODAY) is True


def test_t3_privacy_refusal_still_aborts_the_pass(monkeypatch):
    # Only conductor errors are absorbed per batch. A refusal to send private material
    # off-machine must stay loud, not become "failed 1" in a run that otherwise succeeds.
    from analysis.conductor import PrivateContentError

    monkeypatch.setattr(predictions, "provenance_for_slugs",
                        lambda slugs: [{"source_id": "a-letter", "privacy": "private"}])
    with pytest.raises(PrivateContentError):
        predictions._run_verdicts(_JudgingClient(), [_p("c")], tier=3, today=TODAY)
