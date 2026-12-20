"""The weekly column runner (roadmap #45): headlines -> subject -> pack -> compose -> gate -> files.

Every seam is faked (headlines, embedder, retrieval, generation, article text), so no
conductor, no network and no corpus are touched. Synthetic content throughout.

The spec's three outcomes are deliberately different in loudness, and each is pinned here:
nothing this week (quiet, exit 0, nothing written), unverified (loud, exit 1, a failure record
and **no** email), verified (an email the draft path can pick up).
"""

import json
from datetime import date

import pytest

from analysis import weekly_column_run as runner
from analysis.delivery import email_kind, latest_email_payload, log_path_for

TODAY = date(2026, 12, 19)
AXES = ["fed", "oil", "weather"]
BODY = "In 2022 the Fed raised rates far too slowly, and the bill came due."
GOOD = (
    "Title: The Fed, again\n\n"
    'The Fed "raised rates far too slowly" once before [1].\n\n'
    "This week's news says the same lesson has not been learned [1]."
)
BAD = "Title: Invented\n\nThe Fed did something I never wrote about [9]."


def fake_embed(texts):
    """One axis per keyword: cosine is plain keyword overlap, easy to reason about."""
    return [[1.0 if a in t.casefold() else 0.0 for a in AXES] + [0.01] for t in texts]


def _claim(i, verdict="vindicated"):
    return {"claim": f"fed claim {i}", "date": f"2025-0{1 + i % 9}-01", "slug": f"fed-{i}",
            "title": f"Fed piece {i}", "url": f"https://example.com/fed-{i}",
            "verdict": verdict}


def _positions():
    claims = [_claim(i) for i in range(12)]
    return [{
        "id": "pos:fed", "subject": "fed policy", "aliases": ["fed policy"], "claims": claims,
        "span": [min(c["date"] for c in claims), max(c["date"] for c in claims)],
        "record": {"vindicated": 12, "wrong": 0, "mixed": 0, "unfalsifiable": 0, "pending": 0},
    }]


class Generate:
    """Replays drafts in order (the last one repeats) and records every prompt it was sent."""

    def __init__(self, *drafts):
        self.drafts, self.prompts, self.sources = list(drafts), [], []

    def __call__(self, prompt, sources):
        self.prompts.append(prompt)
        self.sources.append(sources)
        return self.drafts[min(len(self.prompts), len(self.drafts)) - 1]


class Retrieve:
    def __init__(self):
        self.queries = []

    def __call__(self, query, top_k):
        self.queries.append(query)
        return []


def _run(tmp_path, headlines, generate, **kw):
    retrieve = Retrieve()
    outcome = runner.run(
        headlines, _positions(), embed=fake_embed, retrieve=retrieve, generate=generate,
        article_text=lambda slug: BODY, today=TODAY, email_dir=tmp_path / "emails", **kw)
    return outcome, retrieve


def _files(tmp_path):
    root = tmp_path / "emails"
    return sorted(p.name for p in root.iterdir()) if root.exists() else []


FED_NEWS = [{"title": "Fed holds rates as inflation lingers", "source": "wire"}]
QUIET_NEWS = [{"title": "Weather turns cold across the north", "source": "wire"}]


class TestNothingThisWeek:
    def test_no_subject_clears_the_bar_is_a_quiet_success(self, tmp_path):
        generate = Generate(GOOD)
        outcome, _ = _run(tmp_path, QUIET_NEWS, generate)
        assert outcome.status == "nothing"
        assert outcome.exit_code == 0

    def test_nothing_this_week_composes_and_writes_nothing(self, tmp_path):
        generate = Generate(GOOD)
        _run(tmp_path, QUIET_NEWS, generate)
        assert generate.prompts == []
        assert _files(tmp_path) == []
        assert not log_path_for("weekly-column", tmp_path).exists()


class TestNoHeadlines:
    def test_an_empty_feed_is_not_a_quiet_week(self, tmp_path):
        # on_this_day._fetch_headlines swallows network errors and returns []. Reading that
        # as "nothing to say" would silently skip the column whenever the feeds are down.
        generate = Generate(GOOD)
        outcome, _ = _run(tmp_path, [], generate)
        assert outcome.status == "no-headlines"
        assert outcome.exit_code == 2
        assert generate.prompts == [] and _files(tmp_path) == []


class TestVerified:
    def test_writes_the_email_and_its_record(self, tmp_path):
        outcome, _ = _run(tmp_path, FED_NEWS, Generate(GOOD))
        assert outcome.status == "verified" and outcome.exit_code == 0
        assert _files(tmp_path) == [
            "weekly_column_2026-12-19.html", "weekly_column_2026-12-19.json"]

    def test_the_email_is_the_rendered_verified_column(self, tmp_path):
        _run(tmp_path, FED_NEWS, Generate(GOOD))
        html = (tmp_path / "emails" / "weekly_column_2026-12-19.html").read_text()
        assert "The Fed, again" in html
        assert "raised rates far too slowly" in html
        assert "The record on fed policy" in html
        assert "Week of December 19, 2026" in html

    def test_retrieval_is_driven_by_this_weeks_headline(self, tmp_path):
        _, retrieve = _run(tmp_path, FED_NEWS, Generate(GOOD))
        assert retrieve.queries == ["Fed holds rates as inflation lingers"]

    def test_the_prompt_names_the_news_and_the_author(self, tmp_path):
        generate = Generate(GOOD)
        _run(tmp_path, FED_NEWS, generate, author="Prof. Ada Example")
        assert "Prof. Ada Example" in generate.prompts[0]
        assert "THIS WEEK'S NEWS: Fed holds rates as inflation lingers" in generate.prompts[0]

    def test_the_author_signs_the_email(self, tmp_path):
        _run(tmp_path, FED_NEWS, Generate(GOOD), author="Prof. Ada Example")
        html = (tmp_path / "emails" / "weekly_column_2026-12-19.html").read_text()
        assert "Prof. Ada Example" in html

    def test_record_json_keeps_selection_column_and_pack(self, tmp_path):
        _run(tmp_path, FED_NEWS, Generate(GOOD))
        record = json.loads((tmp_path / "emails" / "weekly_column_2026-12-19.json").read_text())
        assert record["status"] == "verified"
        assert record["selection"]["subject_id"] == "pos:fed"
        assert record["selection"]["breakdown"]["score"] >= runner.MIN_SCORE
        assert record["column"]["attempts"] == 1
        assert record["pack"]["sources"], "the pack the gate checked against is kept"

    def test_the_draft_path_picks_it_up(self, tmp_path):
        # The hand-off to D9: delivery's kind registry must find the file and its log record.
        _run(tmp_path, FED_NEWS, Generate(GOOD))
        payload = latest_email_payload(
            tmp_path / "emails", log_path_for("weekly-column", tmp_path),
            tmp_path / "recipients.txt", kind="weekly-column")
        assert payload["email_file"] == "weekly_column_2026-12-19.html"
        assert payload["subject"] == "The weekly column — The Fed, again"
        assert payload["details"]["Headline"] == "Fed holds rates as inflation lingers"
        assert payload["details"]["Subject"] == "fed policy"

    def test_a_rejected_draft_is_retried_with_the_gates_errors(self, tmp_path):
        generate = Generate(BAD, GOOD)
        outcome, _ = _run(tmp_path, FED_NEWS, generate)
        assert outcome.status == "verified"
        assert outcome.column["attempts"] == 2
        assert "[9]" in generate.prompts[1] and "REJECTED" in generate.prompts[1]


class TestUnverified:
    def test_fails_loudly(self, tmp_path):
        outcome, _ = _run(tmp_path, FED_NEWS, Generate(BAD), max_attempts=2)
        assert outcome.status == "unverified"
        assert outcome.exit_code == 1
        assert any("[9]" in e for e in outcome.errors)

    def test_no_email_is_written_and_nothing_is_logged(self, tmp_path):
        # The spec's rule: an unverified column is never rendered or drafted. Nothing the
        # draft path globs for may exist, and the delivery log must not gain a subject line
        # that the *previous* week's email would then be sent under.
        _run(tmp_path, FED_NEWS, Generate(BAD), max_attempts=2)
        pattern = email_kind("weekly-column").pattern
        assert list((tmp_path / "emails").glob(pattern)) == []
        assert not log_path_for("weekly-column", tmp_path).exists()

    def test_the_failure_record_keeps_the_errors_and_the_rejected_draft(self, tmp_path):
        generate = Generate(BAD)
        _run(tmp_path, FED_NEWS, generate, max_attempts=2)
        assert _files(tmp_path) == ["failed_weekly_column_2026-12-19.json"]
        record = json.loads(
            (tmp_path / "emails" / "failed_weekly_column_2026-12-19.json").read_text())
        assert record["status"] == "unverified"
        assert record["attempts"] == 2 == len(generate.prompts)
        assert any("[9]" in e for e in record["errors"])
        assert record["rejected_draft"]["raw"] == BAD
        assert record["selection"]["subject_id"] == "pos:fed"

    def test_last_weeks_verified_email_is_left_alone(self, tmp_path):
        (tmp_path / "emails").mkdir()
        old = tmp_path / "emails" / "weekly_column_2026-12-12.html"
        old.write_text("<html>last week</html>")
        _run(tmp_path, FED_NEWS, Generate(BAD), max_attempts=1)
        assert old.read_text() == "<html>last week</html>"


class TestDeliveryKind:
    def test_weekly_column_is_a_delivery_kind_with_its_own_log(self, tmp_path):
        assert email_kind("weekly-column").label == "Weekly Column"
        assert log_path_for("weekly-column", tmp_path) == tmp_path / "weekly_column.jsonl"

    def test_kinds_do_not_pick_up_each_others_files(self, tmp_path):
        names = ["on_this_day_2026-12-19.html", "weekly_column_2026-12-19.html",
                 "weekly_column_2026-12-19.json", "failed_weekly_column_2026-12-19.json",
                 "year_in_review_2026.html"]
        for name in names:
            (tmp_path / name).write_text("x")
        weekly = sorted(p.name for p in tmp_path.glob(email_kind("weekly-column").pattern))
        others = {p.name for k in ("on-this-day", "year-in-review")
                  for p in tmp_path.glob(email_kind(k).pattern)}
        assert weekly == ["weekly_column_2026-12-19.html"]
        assert "weekly_column_2026-12-19.html" not in others


@pytest.fixture
def live(monkeypatch):
    """Replace every live seam at the module boundary, so main() never reaches the network."""
    generate = Generate(GOOD)
    seams = {"headlines": FED_NEWS}
    monkeypatch.setattr(runner, "_live_headlines", lambda: seams["headlines"])
    monkeypatch.setattr(runner, "_live_embed", lambda texts: fake_embed(texts))
    monkeypatch.setattr(runner, "_live_retrieve", lambda: Retrieve())
    monkeypatch.setattr(runner, "_live_generate", lambda: generate)
    monkeypatch.setattr(runner, "_live_article_text", lambda: (lambda slug: BODY))
    return seams, generate


class TestCli:
    def _positions_file(self, tmp_path):
        path = tmp_path / "positions.json"
        path.write_text(json.dumps({"subjects": _positions()}))
        return path

    def _argv(self, tmp_path, *extra):
        return ["--positions", str(self._positions_file(tmp_path)), "--today", "2026-12-19",
                "--email-dir", str(tmp_path / "emails"), *extra]

    def test_verified_run_writes_the_email_and_exits_zero(self, tmp_path, live, capsys):
        assert runner.main(self._argv(tmp_path)) == 0
        assert "weekly_column_2026-12-19.html" in _files(tmp_path)
        assert "verified" in capsys.readouterr().out

    def test_an_empty_feed_exits_two(self, tmp_path, live):
        live[0]["headlines"] = []
        assert runner.main(self._argv(tmp_path)) == 2
        assert _files(tmp_path) == []

    def test_nothing_this_week_exits_zero_and_says_so(self, tmp_path, live, capsys):
        live[0]["headlines"] = QUIET_NEWS
        assert runner.main(self._argv(tmp_path)) == 0
        assert "nothing this week" in capsys.readouterr().out
        assert _files(tmp_path) == []

    def test_an_unverified_column_exits_one(self, tmp_path, live):
        live[1].drafts = [BAD]
        assert runner.main(self._argv(tmp_path, "--max-attempts", "1")) == 1
        assert _files(tmp_path) == ["failed_weekly_column_2026-12-19.json"]

    def test_dry_run_prints_the_prompt_and_never_composes(self, tmp_path, live, capsys):
        assert runner.main(self._argv(tmp_path, "--dry-run")) == 0
        out = capsys.readouterr().out
        assert "SUBJECT: fed policy" in out
        assert live[1].prompts == [] and _files(tmp_path) == []

    def test_offline_needs_no_live_seam(self, tmp_path, monkeypatch, capsys):
        def boom(*a, **k):
            raise AssertionError("offline touched a live seam")

        for name in ("_live_headlines", "_live_embed", "_live_retrieve", "_live_generate",
                     "_live_article_text"):
            monkeypatch.setattr(runner, name, boom)
        heads = tmp_path / "heads.txt"
        heads.write_text("Fed holds rates as inflation lingers\n")
        argv = self._argv(tmp_path, "--offline", "--headlines", str(heads), "--min-score", "0")
        assert runner.main(argv) == 0
        assert "SUBJECT: fed policy" in capsys.readouterr().out
        assert _files(tmp_path) == []
