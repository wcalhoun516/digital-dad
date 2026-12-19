"""Weekly subject selection (roadmap #44): headlines x positions -> one subject, or none."""

import json
import math
from datetime import date

import pytest

from analysis import subject_selection as sel

TODAY = date(2026, 12, 19)

# Each keyword is one axis, so a text's vector says which keywords it mentions. Cosine between
# a headline and a subject is then plain keyword overlap, which is easy to reason about here.
AXES = ["fed", "tesla", "oil", "bitcoin", "weather"]


def fake_embed(texts):
    vectors = []
    for text in texts:
        low = text.casefold()
        vectors.append([1.0 if axis in low else 0.0 for axis in AXES] + [0.01])
    return vectors


class CountingEmbed:
    def __init__(self):
        self.calls = 0

    def __call__(self, texts):
        self.calls += 1
        return fake_embed(texts)


def claim(text, verdict="vindicated", day="2025-06-01"):
    return {"claim": text, "date": day, "slug": f"s-{abs(hash(text)) % 997}", "verdict": verdict}


def position(pid, subject, claims, aliases=None):
    dates = [c["date"] for c in claims]
    return {
        "id": pid,
        "subject": subject,
        "aliases": aliases or [subject],
        "claims": claims,
        "span": [min(dates), max(dates)] if dates else [None, None],
    }


DEEP_FED = position("pos:fed", "fed policy", [claim(f"fed claim {i}") for i in range(30)])
THIN_TESLA = position("pos:tesla", "tesla", [claim("tesla is overvalued")])
OIL = position("pos:oil", "oil", [claim(f"oil claim {i}") for i in range(10)])
BITCOIN = position("pos:bitcoin", "bitcoin", [claim(f"bitcoin claim {i}") for i in range(10)])
# Other subjects he wrote on, so "what his writing has in common" is not one subject.
BACKGROUND = [THIN_TESLA, OIL, BITCOIN]


def hub_embed(texts):
    """Every text also carries one large shared component, the way every sbert vector of
    economics prose leans the same way. Raw cosine then calls everything a match."""
    return [v[:-1] + [3.0] for v in fake_embed(texts)]


class TestSelect:
    def test_a_deep_adjudicated_subject_beats_a_thin_one_at_equal_match(self):
        headlines = ["Tesla shares slide", "Fed holds rates"]
        chosen = sel.select(headlines, [THIN_TESLA, DEEP_FED, OIL, BITCOIN], embed=fake_embed,
                            today=TODAY)
        assert chosen.subject_id == "pos:fed"
        assert chosen.headline == "Fed holds rates"

    def test_nothing_this_week_when_every_candidate_is_below_the_bar(self):
        headlines = ["Weather turns cold across Europe"]
        assert sel.select(headlines, [DEEP_FED, THIN_TESLA], embed=fake_embed, today=TODAY) is None

    def test_no_headlines_is_nothing_this_week(self):
        assert sel.select([], [DEEP_FED], embed=fake_embed, today=TODAY) is None

    def test_blank_headlines_are_ignored(self):
        assert sel.select(["", "   "], [DEEP_FED], embed=fake_embed, today=TODAY) is None

    def test_no_positions_is_nothing_this_week(self):
        assert sel.select(["Fed holds rates"], [], embed=fake_embed, today=TODAY) is None

    def test_the_bar_is_a_parameter(self):
        headlines = ["Fed holds rates"]
        assert sel.select(headlines, [DEEP_FED], embed=fake_embed, today=TODAY,
                          min_score=1.01) is None

    def test_a_single_subject_still_matches(self):
        """Nothing to contrast with: the match is plain cosine (a second, small corpus)."""
        chosen = sel.select(["Fed holds rates"], [DEEP_FED], embed=fake_embed, today=TODAY)
        assert chosen.subject_id == "pos:fed"
        assert chosen.match > 0.95

    def test_the_query_for_the_evidence_pack_is_the_headline(self):
        chosen = sel.select(["Fed holds rates"], [DEEP_FED, *BACKGROUND], embed=fake_embed,
                            today=TODAY)
        assert chosen.query == "Fed holds rates"
        assert chosen.position is DEEP_FED

    def test_dict_headlines_keep_their_title(self):
        headlines = [{"title": "Fed holds rates", "source": "https://feed.example/rss"}]
        chosen = sel.select(headlines, [DEEP_FED], embed=fake_embed, today=TODAY)
        assert chosen.headline == "Fed holds rates"
        assert chosen.source == "https://feed.example/rss"


class TestScore:
    def test_the_four_factors_multiply_to_the_score(self):
        ranked = sel.rank(["Fed holds rates"], [DEEP_FED, *BACKGROUND], embed=fake_embed,
                          today=TODAY)
        c = ranked[0]
        assert c.score > 0
        b = c.breakdown()
        assert set(b) == {"match", "depth", "coverage", "recency", "score"}
        assert b["score"] == pytest.approx(b["match"] * b["depth"] * b["coverage"] * b["recency"])
        for factor in ("match", "depth", "coverage", "recency"):
            assert 0.0 <= b[factor] <= 1.0

    def test_depth_grows_with_claims_and_saturates_below_one(self):
        assert sel.depth_factor(1) < sel.depth_factor(5) < sel.depth_factor(50) < 1.0
        assert sel.depth_factor(sel.DEPTH_HALF) == pytest.approx(0.5)
        assert sel.depth_factor(0) == 0.0

    def test_coverage_favours_adjudicated_claims(self):
        settled = [claim("a", "vindicated"), claim("b", "wrong"), claim("c", "mixed")]
        open_ = [claim("a", "pending"), claim("b", "pending"), claim("c", "unfalsifiable")]
        assert sel.coverage_factor(settled) > sel.coverage_factor(open_) > 0.0

    def test_recency_halves_per_half_life(self):
        assert sel.recency_factor("2026-12-19", TODAY) == pytest.approx(1.0)
        older = date(TODAY.year - int(sel.RECENCY_HALF_LIFE_YEARS), 12, 19).isoformat()
        assert sel.recency_factor(older, TODAY) == pytest.approx(0.5, abs=0.01)

    def test_recency_follows_his_latest_claim_not_his_first(self):
        long_run = position("pos:fed", "fed policy", [claim("fed early", day="2012-01-01"),
                                                     claim("fed late", day="2026-06-19")])
        ranked = sel.rank(["Fed holds rates"], [long_run, *BACKGROUND], embed=fake_embed,
                          today=TODAY)
        fed = next(c for c in ranked if c.subject_id == "pos:fed")
        assert fed.recency == pytest.approx(sel.recency_factor("2026-06-19", TODAY))

    def test_recency_falls_back_to_claim_dates_when_the_span_is_missing(self):
        unspanned = dict(DEEP_FED, span=[None, None])
        ranked = sel.rank(["Fed holds rates"], [unspanned, *BACKGROUND], embed=fake_embed,
                          today=TODAY)
        fed = next(c for c in ranked if c.subject_id == "pos:fed")
        assert fed.recency == pytest.approx(sel.recency_factor("2025-06-01", TODAY))

    def test_an_undated_subject_has_no_recency(self):
        assert sel.recency_factor(None, TODAY) == 0.0
        assert sel.recency_factor("not a date", TODAY) == 0.0

    def test_a_negative_similarity_is_no_match_not_a_negative_score(self):
        def opposite(texts):
            return [[-1.0, 0.0] if "fed" in t.casefold() and "rates" in t else [1.0, 0.0]
                    for t in texts]

        ranked = sel.rank(["Fed holds rates"], [DEEP_FED], embed=opposite, today=TODAY)
        assert ranked[0].match == 0.0
        assert ranked[0].score == 0.0

    def test_a_stale_subject_loses_to_a_recent_one(self):
        old = position("pos:old-fed", "fed policy", [claim(f"fed {i}", day="2020-01-01")
                                                     for i in range(30)])
        ranked = sel.rank(["Fed holds rates"], [old, DEEP_FED, *BACKGROUND], embed=fake_embed,
                          today=TODAY)
        assert [c.subject_id for c in ranked][:2] == ["pos:fed", "pos:old-fed"]
        assert ranked[1].score > 0


class TestHubness:
    def test_a_component_every_text_shares_is_no_evidence_of_a_match(self):
        """Measured 2026-12-19: on raw sbert cosine the deepest subjects scored 0.44-0.55
        against every headline, a James Bond game included. Match must be relative to what
        his writing has in common."""
        assert sel.select(["Weather turns cold across Europe"], [DEEP_FED, *BACKGROUND],
                          embed=hub_embed, today=TODAY) is None

    def test_the_shared_component_does_not_hide_a_real_match(self):
        chosen = sel.select(["Oil prices jump"], [DEEP_FED, *BACKGROUND], embed=hub_embed,
                            today=TODAY)
        assert chosen.subject_id == "pos:oil"

    def test_a_subject_matches_on_its_most_relevant_claim_not_their_average(self):
        mostly_fed = position("pos:economy", "economy",
                              [claim(f"fed claim {i}") for i in range(9)] + [claim("oil glut")])
        ranked = sel.rank(["Oil prices jump"], [mostly_fed, DEEP_FED, THIN_TESLA, BITCOIN],
                          embed=fake_embed, today=TODAY)
        economy = next(c for c in ranked if c.subject_id == "pos:economy")
        assert economy.match > 0.95


class TestRank:
    def test_ties_break_by_subject_id_whatever_the_input_order(self):
        twin_b = dict(DEEP_FED, id="pos:b")
        twin_a = dict(DEEP_FED, id="pos:a")
        for order in ([twin_b, twin_a], [twin_a, twin_b]):
            ranked = sel.rank(["Fed holds rates"], order + BACKGROUND, embed=fake_embed,
                              today=TODAY)
            assert [c.subject_id for c in ranked][:2] == ["pos:a", "pos:b"]
            assert ranked[0].score == ranked[1].score > 0

    def test_each_subject_appears_once_with_its_best_headline(self):
        headlines = ["Tesla and the Fed", "Fed holds rates"]
        ranked = sel.rank(headlines, [DEEP_FED], embed=fake_embed, today=TODAY)
        assert len(ranked) == 1
        assert ranked[0].headline == "Fed holds rates"

    def test_positions_without_claims_are_never_candidates(self):
        empty = position("pos:empty", "fed policy", [])
        ranked = sel.rank(["Fed holds rates"], [empty], embed=fake_embed, today=TODAY)
        assert ranked == []

    def test_everything_is_embedded_in_one_call(self):
        embed = CountingEmbed()
        sel.rank(["Fed holds rates", "Tesla slides"], [DEEP_FED, THIN_TESLA], embed=embed,
                 today=TODAY)
        assert embed.calls == 1


class TestHeadlinesFile:
    def test_text_file_is_one_headline_per_line(self, tmp_path):
        path = tmp_path / "h.txt"
        path.write_text("Fed holds rates\n\n  Tesla slides  \n# a comment\n", encoding="utf-8")
        assert sel.load_headlines(path) == [
            {"title": "Fed holds rates", "source": str(path)},
            {"title": "Tesla slides", "source": str(path)},
        ]

    def test_json_file_takes_strings_or_objects(self, tmp_path):
        path = tmp_path / "h.json"
        path.write_text(json.dumps(["Fed holds rates", {"title": "Tesla slides",
                                                         "source": "bbc"}]), encoding="utf-8")
        assert sel.load_headlines(path) == [
            {"title": "Fed holds rates", "source": str(path)},
            {"title": "Tesla slides", "source": "bbc"},
        ]


    def test_a_headline_that_starts_with_a_hash_is_kept(self, tmp_path):
        path = tmp_path / "h.txt"
        path.write_text("#1 Fed holds rates\n# a comment\n#\n", encoding="utf-8")
        assert [h["title"] for h in sel.load_headlines(path)] == ["#1 Fed holds rates"]

    @pytest.mark.parametrize("payload", ['{"headlines": ["Fed holds rates"]}', '"Fed"'])
    def test_a_json_file_that_is_not_a_list_is_refused(self, tmp_path, payload):
        path = tmp_path / "h.json"
        path.write_text(payload, encoding="utf-8")
        with pytest.raises(ValueError, match="list"):
            sel.load_headlines(path)


class TestLexicalEmbed:
    def test_shared_words_are_closer_than_unrelated_ones(self):
        a, b, c = sel.lexical_embed(["Fed raises interest rates", "interest rates and the Fed",
                                     "Penguins waddle on ice"])

        def cos(x, y):
            return sum(i * j for i, j in zip(x, y)) / (
                math.sqrt(sum(i * i for i in x)) * math.sqrt(sum(j * j for j in y)))

        assert cos(a, b) > 0.5
        assert cos(a, c) == pytest.approx(0.0)


class TestCli:
    def write_positions(self, tmp_path):
        path = tmp_path / "positions.json"
        path.write_text(json.dumps({"meta": {}, "subjects": [DEEP_FED, THIN_TESLA]}),
                        encoding="utf-8")
        return path

    def test_offline_prints_a_ranked_table(self, tmp_path, capsys, monkeypatch):
        monkeypatch.setattr(sel, "_live_embed", None)  # the conductor must not be touched
        heads = tmp_path / "h.txt"
        heads.write_text("Fed policy holds rates\n", encoding="utf-8")
        code = sel.main(["--offline", "--headlines", str(heads),
                         "--positions", str(self.write_positions(tmp_path)),
                         "--today", "2026-12-19", "--min-score", "0"])
        out = capsys.readouterr().out
        assert code == 0
        assert "pos:fed" in out
        assert "Fed policy holds rates" in out

    def test_nothing_this_week_is_printed_and_is_not_an_error(self, tmp_path, capsys):
        heads = tmp_path / "h.txt"
        heads.write_text("Penguins waddle on ice\n", encoding="utf-8")
        code = sel.main(["--offline", "--headlines", str(heads),
                         "--positions", str(self.write_positions(tmp_path)),
                         "--today", "2026-12-19"])
        assert code == 0
        assert "nothing this week" in capsys.readouterr().out

    def test_json_output_names_the_choice_and_its_breakdown(self, tmp_path, capsys):
        heads = tmp_path / "h.txt"
        heads.write_text("Fed policy holds rates\n", encoding="utf-8")
        sel.main(["--offline", "--json", "--headlines", str(heads),
                  "--positions", str(self.write_positions(tmp_path)),
                  "--today", "2026-12-19", "--min-score", "0"])
        doc = json.loads(capsys.readouterr().out)
        assert doc["selected"]["subject_id"] == "pos:fed"
        assert doc["selected"]["query"] == "Fed policy holds rates"
        assert set(doc["selected"]["breakdown"]) == {"match", "depth", "coverage", "recency",
                                                      "score"}
        assert doc["ranked"][0]["subject_id"] == "pos:fed"

    def test_json_nothing_this_week_is_null(self, tmp_path, capsys):
        heads = tmp_path / "h.txt"
        heads.write_text("Penguins waddle on ice\n", encoding="utf-8")
        sel.main(["--offline", "--json", "--headlines", str(heads),
                  "--positions", str(self.write_positions(tmp_path)),
                  "--today", "2026-12-19"])
        assert json.loads(capsys.readouterr().out)["selected"] is None

    def test_no_headlines_at_all_is_an_error_not_a_quiet_week(self, tmp_path, capsys,
                                                               monkeypatch):
        """_fetch_headlines swallows feed errors and returns []: an outage must not read as
        'nothing this week', or a runner would skip the column for the wrong reason."""
        monkeypatch.setattr(sel, "_live_headlines", lambda: [])
        monkeypatch.setattr(sel, "_live_embed", None)
        code = sel.main(["--positions", str(self.write_positions(tmp_path)),
                         "--today", "2026-12-19"])
        captured = capsys.readouterr()
        assert code == 2
        assert "no headlines" in captured.err
        assert "nothing this week" not in captured.out

    def test_offline_without_a_file_uses_the_committed_sample(self, capsys):
        assert sel.main(["--offline", "--today", "2026-12-19"]) == 0
        assert capsys.readouterr().out.strip()
