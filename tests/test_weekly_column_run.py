"""The weekly column runner (roadmap #45): headlines -> subject -> pack -> compose -> gate -> files.

Every seam is faked (headlines, embedder, retrieval, generation, article text), so no
conductor, no network and no corpus are touched. Synthetic content throughout.

The spec's three outcomes are deliberately different in loudness, and each is pinned here:
nothing this week (quiet, exit 0, no email), unverified (loud, exit 3, a failure record and
**no** email), verified (an email the draft path can pick up). Every run that gets an outcome
appends one status record, and the draft path takes its file from the newest record only, so a
failed or quiet week can never hand last week's column on as this week's.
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


def _records(tmp_path):
    path = log_path_for("weekly-column", tmp_path)
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def _payload(tmp_path):
    return latest_email_payload(tmp_path / "emails", log_path_for("weekly-column", tmp_path),
                                tmp_path / "recipients.txt", kind="weekly-column")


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

    def test_nothing_this_week_composes_nothing_and_writes_no_email(self, tmp_path):
        generate = Generate(GOOD)
        _run(tmp_path, QUIET_NEWS, generate)
        assert generate.prompts == []
        assert _files(tmp_path) == []

    def test_nothing_this_week_is_recorded(self, tmp_path):
        _run(tmp_path, QUIET_NEWS, Generate(GOOD))
        [record] = _records(tmp_path)
        assert record["status"] == "nothing" and record["today"] == "2026-12-19"
        assert "email_file" not in record


class TestNoHeadlines:
    def test_an_empty_feed_is_not_a_quiet_week(self, tmp_path):
        # on_this_day._fetch_headlines swallows network errors and returns []. Reading that
        # as "nothing to say" would silently skip the column whenever the feeds are down.
        generate = Generate(GOOD)
        outcome, _ = _run(tmp_path, [], generate)
        assert outcome.status == "no-headlines"
        assert outcome.exit_code == 2
        assert generate.prompts == [] and _files(tmp_path) == []
        assert [r["status"] for r in _records(tmp_path)] == ["no-headlines"]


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
        payload = _payload(tmp_path)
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
        # Not 1: that is what a Python traceback exits with, and the cron log must be able to
        # tell "the gate said no" from "the runner crashed".
        assert outcome.exit_code == 3
        assert any("[9]" in e for e in outcome.errors)

    def test_no_email_is_written_and_nothing_is_draftable(self, tmp_path):
        # The spec's rule: an unverified column is never rendered or drafted.
        _run(tmp_path, FED_NEWS, Generate(BAD), max_attempts=2)
        pattern = email_kind("weekly-column").pattern
        assert list((tmp_path / "emails").glob(pattern)) == []
        assert _payload(tmp_path) is None
        [record] = _records(tmp_path)
        assert record["status"] == "unverified" and "email_file" not in record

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


class TestDraftPathAcrossRuns:
    """The draft path pairs the email with the newest run record, never the newest file."""

    def _verified(self, tmp_path, day, title):
        draft = GOOD.replace("The Fed, again", title)
        retrieve = Retrieve()
        return runner.run(FED_NEWS, _positions(), embed=fake_embed, retrieve=retrieve,
                          generate=Generate(draft), article_text=lambda slug: BODY,
                          today=day, email_dir=tmp_path / "emails")

    def test_a_failed_week_after_a_verified_one_offers_nothing(self, tmp_path):
        self._verified(tmp_path, date(2026, 12, 12), "Last week")
        _run(tmp_path, FED_NEWS, Generate(BAD), max_attempts=1)
        assert _payload(tmp_path) is None

    def test_a_quiet_week_after_a_verified_one_offers_nothing(self, tmp_path):
        self._verified(tmp_path, date(2026, 12, 12), "Last week")
        _run(tmp_path, QUIET_NEWS, Generate(GOOD))
        assert _payload(tmp_path) is None

    def test_a_feed_outage_after_a_verified_week_offers_nothing(self, tmp_path):
        self._verified(tmp_path, date(2026, 12, 12), "Last week")
        _run(tmp_path, [], Generate(GOOD))
        assert _payload(tmp_path) is None

    def test_a_same_day_failed_rerun_withdraws_the_column(self, tmp_path):
        self._verified(tmp_path, TODAY, "Earlier today")
        _run(tmp_path, FED_NEWS, Generate(BAD), max_attempts=1)
        assert _payload(tmp_path) is None

    def test_a_backfill_is_paired_with_its_own_subject(self, tmp_path):
        # Newest by filename (12-19) is not the newest run (the 12-05 backfill). The subject
        # line and the body must come from the same run.
        self._verified(tmp_path, TODAY, "This week")
        self._verified(tmp_path, date(2026, 12, 5), "Backfill")
        payload = _payload(tmp_path)
        assert payload["email_file"] == "weekly_column_2026-12-05.html"
        assert payload["subject"] == "The weekly column — Backfill"
        assert "Backfill" in payload["html_body"]

    def test_a_record_naming_a_missing_file_offers_nothing(self, tmp_path):
        outcome = self._verified(tmp_path, TODAY, "Gone")
        outcome.paths[0].rename(tmp_path / "moved-away.html")
        assert _payload(tmp_path) is None

    def _hand_record(self, tmp_path, **record):
        with open(log_path_for("weekly-column", tmp_path), "a") as f:
            f.write(json.dumps(record) + "\n")

    def test_a_record_must_say_verified_even_if_it_names_a_file(self, tmp_path):
        # Fail closed on a hand-edited or older record: naming a file is not enough.
        outcome = self._verified(tmp_path, TODAY, "Fine")
        self._hand_record(tmp_path, status="unverified", email_file=str(outcome.paths[0]))
        assert _payload(tmp_path) is None

    def test_a_record_naming_a_non_email_file_offers_nothing(self, tmp_path):
        # The failure record sits in the same directory; it must never be drafted as an email.
        _run(tmp_path, FED_NEWS, Generate(BAD), max_attempts=1)
        failed = tmp_path / "emails" / "failed_weekly_column_2026-12-19.json"
        self._hand_record(tmp_path, status="verified", email_file=str(failed))
        assert _payload(tmp_path) is None

    def test_a_record_naming_a_file_elsewhere_offers_nothing(self, tmp_path):
        # Another --email-dir under the same parent shares the log; its file is not ours.
        other = tmp_path / "elsewhere"
        runner.run(FED_NEWS, _positions(), embed=fake_embed, retrieve=Retrieve(),
                   generate=Generate(GOOD), article_text=lambda slug: BODY, today=TODAY,
                   email_dir=other)
        (tmp_path / "emails").mkdir()
        (tmp_path / "emails" / "weekly_column_2026-12-19.html").write_text("<html>x</html>")
        assert _payload(tmp_path) is None


class RetrieveHits:
    """Two passage-only hits: one on the subject, one that only shares the news's words."""

    def __call__(self, query, top_k):
        return [{"slug": s, "title": f"Title {s}", "date": "2024-01-01",
                 "url": f"https://example.com/{s}", "snippet": f"passage from {s}"}
                for s in ("fed-extra", "oil-piece")][:top_k]


class TestRelevanceGate:
    """The headline retrieves; the subject decides which passages may stay (12-20 drift)."""

    def _gated(self, tmp_path, **kw):
        seen = []

        def relevance_for(position):
            seen.append(position["id"])
            return {"fed-extra": 0.6, "oil-piece": -0.2}.get

        outcome = runner.run(
            FED_NEWS, _positions(), embed=fake_embed, retrieve=RetrieveHits(),
            generate=Generate(GOOD), article_text=lambda slug: BODY, today=TODAY,
            email_dir=tmp_path / "emails", relevance_for=relevance_for, **kw)
        return outcome, seen

    def test_scored_against_the_selected_position(self, tmp_path):
        _, seen = self._gated(tmp_path)
        assert seen == ["pos:fed"]

    def test_an_off_subject_passage_never_reaches_the_composer(self, tmp_path):
        outcome, _ = self._gated(tmp_path)
        slugs = [s["slug"] for s in outcome.pack["sources"]]
        assert "fed-extra" in slugs and "oil-piece" not in slugs
        assert outcome.pack["relevance"]["dropped"][0]["slug"] == "oil-piece"

    def test_the_run_record_counts_dropped_passages(self, tmp_path):
        outcome, _ = self._gated(tmp_path)
        assert outcome.status == "verified"
        [record] = _records(tmp_path)
        assert record["dropped_passages"] == 1

    def test_the_saved_pack_keeps_the_drop_audit(self, tmp_path):
        self._gated(tmp_path)
        saved = json.loads((tmp_path / "emails" / "weekly_column_2026-12-19.json").read_text())
        assert saved["pack"]["relevance"]["dropped"][0]["slug"] == "oil-piece"

    def test_an_unverified_record_counts_them_too(self, tmp_path):
        seen = []
        outcome = runner.run(
            FED_NEWS, _positions(), embed=fake_embed, retrieve=RetrieveHits(),
            generate=Generate(BAD), article_text=lambda slug: BODY, today=TODAY,
            email_dir=tmp_path / "emails", max_attempts=1,
            relevance_for=lambda position: seen.append(1) or {"oil-piece": -0.2}.get)
        assert outcome.status == "unverified"
        assert _records(tmp_path)[0]["dropped_passages"] == 2  # fed-extra unscored here

    def test_without_a_scorer_the_pack_is_ungated(self, tmp_path):
        outcome = runner.run(
            FED_NEWS, _positions(), embed=fake_embed, retrieve=RetrieveHits(),
            generate=Generate(GOOD), article_text=lambda slug: BODY, today=TODAY,
            email_dir=tmp_path / "emails")
        assert "relevance" not in outcome.pack
        assert "dropped_passages" not in _records(tmp_path)[0]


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
    monkeypatch.setattr(runner, "_live_relevance", lambda: (lambda position: (lambda slug: 1.0)))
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

    def test_an_unverified_column_exits_three(self, tmp_path, live):
        live[1].drafts = [BAD]
        assert runner.main(self._argv(tmp_path, "--max-attempts", "1")) == 3
        assert _files(tmp_path) == ["failed_weekly_column_2026-12-19.json"]

    def test_a_quiet_week_never_builds_the_compose_seams(self, tmp_path, live, monkeypatch):
        # Retrieval loads the embeddings export and generation opens a conductor client. A
        # quiet week needs neither, so a missing export must not turn exit 0 into a crash.
        def boom():
            raise AssertionError("built a seam a quiet week does not use")

        live[0]["headlines"] = QUIET_NEWS
        for name in ("_live_retrieve", "_live_generate", "_live_article_text"):
            monkeypatch.setattr(runner, name, boom)
        assert runner.main(self._argv(tmp_path)) == 0

    def test_a_quiet_week_never_loads_the_relevance_index(self, tmp_path, live, monkeypatch):
        def boom():
            raise AssertionError("loaded the article index on a quiet week")

        live[0]["headlines"] = QUIET_NEWS
        monkeypatch.setattr(runner, "_live_relevance", boom)
        assert runner.main(self._argv(tmp_path)) == 0

    def test_a_live_run_gates_the_pack(self, tmp_path, live, monkeypatch):
        monkeypatch.setattr(runner, "_live_retrieve", lambda: RetrieveHits())
        monkeypatch.setattr(runner, "_live_relevance",
                            lambda: (lambda position: {"fed-extra": 0.6}.get))
        assert runner.main(self._argv(tmp_path)) == 0
        saved = json.loads((tmp_path / "emails" / "weekly_column_2026-12-19.json").read_text())
        assert [d["slug"] for d in saved["pack"]["relevance"]["dropped"]] == ["oil-piece"]

    def test_dry_run_gates_the_pack_and_lists_what_it_dropped(self, tmp_path, live,
                                                             monkeypatch, capsys):
        monkeypatch.setattr(runner, "_live_retrieve", lambda: RetrieveHits())
        monkeypatch.setattr(runner, "_live_relevance",
                            lambda: (lambda position: {"fed-extra": 0.6, "oil-piece": -0.2}.get))
        assert runner.main(self._argv(tmp_path, "--dry-run")) == 0
        out = capsys.readouterr().out
        assert "dropped off-subject: oil-piece (-0.2)" in out
        assert "passage from oil-piece" not in out
        assert "passage from fed-extra" in out

    def test_offline_never_loads_the_relevance_index(self, tmp_path, monkeypatch, capsys):
        def boom(*a, **k):
            raise AssertionError("offline loaded the article index")

        monkeypatch.setattr(runner, "_live_relevance", boom)
        heads = tmp_path / "heads.txt"
        heads.write_text("Fed holds rates as inflation lingers\n")
        argv = self._argv(tmp_path, "--offline", "--headlines", str(heads), "--min-score", "0")
        assert runner.main(argv) == 0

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
