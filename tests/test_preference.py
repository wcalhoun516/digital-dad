"""Tests for training/preference.py — synthetic preference pairs (roadmap #55)."""

import json

import pytest

from training import preference as pref

LEAD = "Semiconductors are the new oil."
REST = (
    "In 2023 Taiwan made 92% of the leading-edge chips, and the 7th Fleet is what stands "
    "between that output and Beijing. Washington spent $52 billion to change the arithmetic, "
    "and it has not changed much yet. Fabs take years to build and decades to pay back."
)
PASSAGE = f"{LEAD} {REST}"


def bland(text: str) -> str:
    """A same-length, no-shared-phrase rewrite that keeps every figure — a good reply."""
    out = []
    for i, word in enumerate(text.split()):
        figure = pref.figures(word)
        out.append(word if figure else f"plain{i}")
    return " ".join(out)


def fake_chat(replies):
    """A conductor stand-in: returns ``replies`` in order, recording every prompt."""
    calls = []

    def chat(prompt):
        calls.append(prompt)
        reply = replies[len(calls) - 1] if isinstance(replies, list) else replies(prompt)
        return reply, "fake-model"

    chat.calls = calls
    return chat


def _split(n_train=4, n_valid=2):
    paras = lambda s: "\n\n".join(  # noqa: E731
        f"{s} paragraph {p} opens here. " + " ".join(f"W{s}x{p}y{w}" for w in range(60)) + "."
        for p in range(6)
    )
    train = [f"t{i}" for i in range(n_train)]
    valid = [f"v{i}" for i in range(n_valid)]
    return {
        "bodies": {s: paras(s) for s in train + valid},
        "titles": {s: f"Why {s} matters for chips" for s in train + valid},
        "train_slugs": train,
        "valid_slugs": valid,
        "n_reserved": 0,
    }


def _rest_of(prompt: str) -> str:
    return prompt.split("Passage:\n", 1)[1].strip()


good_chat = lambda: fake_chat(lambda p: bland(_rest_of(p)))  # noqa: E731


# --- passages -----------------------------------------------------------------------------


class TestPassages:
    def test_prompt_carries_the_lead_and_chosen_is_his_remainder(self):
        [p] = pref.passages_for("Why chips matter", PASSAGE)
        assert LEAD in p["prompt"] and p["chosen"] == REST

    def test_prompt_names_no_one(self):
        """The subject seam: the pair prompt is the continue-passage shape, with no persona."""
        [p] = pref.passages_for("Why chips matter", PASSAGE)
        assert "Calhoun" not in p["prompt"] and "Forbes" not in p["prompt"]

    def test_a_passage_too_short_to_carry_a_voice_is_skipped(self):
        assert pref.passages_for("t", f"{LEAD} Short remainder here.") == []

    def test_long_bodies_split_into_budgeted_passages(self):
        body = _split()["bodies"]["t0"]
        passages = pref.passages_for("t", body, max_chars=700)
        assert len(passages) > 1 and all(len(p["chosen"]) <= 700 for p in passages)


# --- reply cleaning and the rejection filter ------------------------------------------------


class TestCleanReply:
    @pytest.mark.parametrize(
        "reply",
        [
            "Here is the rewritten passage:\n\nThe text.",
            "Sure! Here's a neutral version:\nThe text.",
            "Rewritten passage:\nThe text.",
            '"The text."',
            "```\nThe text.\n```",
            "The text.\n\nNote: I kept every figure and removed the irony.",
            # a title the prompt forbids (seen live on 2026-12-22)
            "**PCE Inflation Rate Trends**\n\nThe text.",
            "## Inflation trends\nThe text.",
        ],
    )
    def test_strips_the_wrapper_and_keeps_the_prose(self, reply):
        assert pref.clean_reply(reply) == "The text."

    def test_leaves_a_plain_reply_alone(self):
        assert pref.clean_reply("  The text. More text.  ") == "The text. More text."


class TestFigures:
    def test_reads_standalone_numbers_not_digits_inside_words(self):
        assert pref.figures("In 2023 a1p0 cost $52 billion, 92%, 1,200 units; 7thfleet") == {
            "2023",
            "52",
            "92",
            "1200",
            "7",
        }


class TestRejectReason:
    def test_a_good_rewrite_is_accepted(self):
        assert pref.reject_reason(REST, bland(REST)) is None

    def test_empty(self):
        assert pref.reject_reason(REST, "  ") == "empty"

    def test_too_short(self):
        """DPO's known length bias: a short rejected teaches 'longer is better', not voice."""
        half = " ".join(bland(REST).split()[: len(REST.split()) // 2])
        assert pref.reject_reason(REST, half) == "length"

    def test_too_long(self):
        assert pref.reject_reason(REST, bland(REST) + " " + bland(REST)) == "length"

    def test_a_near_copy_is_not_a_contrast(self):
        assert pref.reject_reason(REST, REST.replace("much", "a lot")) == "copy"

    def test_dropping_most_figures_changes_content_not_voice(self):
        stripped = " ".join("x" if pref.figures(w) else w for w in bland(REST).split())
        assert pref.reject_reason(REST, stripped) == "figures"

    def test_spelling_out_one_figure_is_tolerated(self):
        """'4th' → 'fourth' is what a real rewrite does (seen in the 12-22 probe)."""
        assert pref.reject_reason(REST, bland(REST).replace("7th", "seventh")) is None


# --- rewrite with one length retry ---------------------------------------------------------


class TestRewrite:
    def test_one_good_reply_is_one_call(self):
        chat = fake_chat([bland(REST)])
        out = pref.rewrite(REST, chat)
        assert out["rejected"] == bland(REST) and out["reason"] is None and len(chat.calls) == 1
        assert out["model"] == "fake-model"

    def test_a_short_reply_is_retried_once_with_the_word_counts(self):
        short = " ".join(bland(REST).split()[:10])
        chat = fake_chat([short, bland(REST)])
        out = pref.rewrite(REST, chat)
        assert out["reason"] is None and len(chat.calls) == 2
        assert "10 words" in chat.calls[1] and f"{len(REST.split())} words" in chat.calls[1]

    def test_a_reply_still_off_after_the_retry_keeps_its_reason(self):
        short = " ".join(bland(REST).split()[:10])
        out = pref.rewrite(REST, fake_chat([short, short]))
        assert out["reason"] == "length" and out["attempts"] == 2

    def test_a_copy_is_not_retried(self):
        chat = fake_chat([REST])
        assert pref.rewrite(REST, chat)["reason"] == "copy" and len(chat.calls) == 1

    def test_the_rewrite_prompt_carries_the_target_length(self):
        chat = fake_chat([bland(REST)])
        pref.rewrite(REST, chat)
        assert f"{len(REST.split())} words" in chat.calls[0] and REST in chat.calls[0]


# --- cache --------------------------------------------------------------------------------


class TestCache:
    def test_round_trips_across_instances(self, tmp_path):
        path = tmp_path / "c.jsonl"
        pref.RewriteCache(path).put(REST, {"rejected": "x", "reason": None, "model": "m"})
        assert pref.RewriteCache(path).get(REST)["rejected"] == "x"

    def test_a_new_prompt_version_misses(self, tmp_path, monkeypatch):
        path = tmp_path / "c.jsonl"
        pref.RewriteCache(path).put(REST, {"rejected": "x", "reason": None, "model": "m"})
        monkeypatch.setattr(pref, "REWRITE_VERSION", pref.REWRITE_VERSION + 1)
        assert pref.RewriteCache(path).get(REST) is None

    def test_a_torn_last_line_is_ignored(self, tmp_path):
        path = tmp_path / "c.jsonl"
        pref.RewriteCache(path).put(REST, {"rejected": "x", "reason": None, "model": "m"})
        with open(path, "a") as f:
            f.write('{"key": "abc", "rej')
        assert pref.RewriteCache(path).get(REST)["rejected"] == "x"


# --- building pairs ------------------------------------------------------------------------


class TestBuildPairs:
    def test_pairs_follow_the_article_split(self, tmp_path):
        split = _split()
        out = pref.build_pairs(split, good_chat(), pref.RewriteCache(tmp_path / "c.jsonl"))
        sides = {
            side: {p["prompt"].split(" paragraph")[0].rsplit("\n", 1)[-1] for p in out[side]}
            for side in ("train", "valid")
        }
        assert sides["train"] == set(split["train_slugs"])
        assert sides["valid"] == set(split["valid_slugs"])

    def test_records_are_exactly_prompt_chosen_rejected(self, tmp_path):
        out = pref.build_pairs(_split(), good_chat(), pref.RewriteCache(tmp_path / "c.jsonl"))
        assert all(set(p) == {"prompt", "chosen", "rejected"} for p in out["train"] + out["valid"])

    def test_a_second_run_is_served_from_the_cache(self, tmp_path):
        cache = tmp_path / "c.jsonl"
        first = pref.build_pairs(_split(), good_chat(), pref.RewriteCache(cache))
        chat = good_chat()
        second = pref.build_pairs(_split(), chat, pref.RewriteCache(cache))
        assert chat.calls == [] and second["train"] == first["train"]
        assert second["n_cached"] == first["n_called"] > 0

    def test_limit_caps_new_calls_and_samples_both_sides(self, tmp_path):
        chat = good_chat()
        out = pref.build_pairs(_split(), chat, pref.RewriteCache(tmp_path / "c.jsonl"), limit=8)
        assert len(chat.calls) == 8 and out["n_uncached"] == out["n_passages"] - 8
        assert out["train"] and out["valid"]

    def test_dry_run_calls_nothing(self, tmp_path):
        out = pref.build_pairs(_split(), None, pref.RewriteCache(tmp_path / "c.jsonl"))
        assert out["train"] == [] and out["n_uncached"] == out["n_passages"] > 0

    def test_cached_replies_are_recleaned_so_a_cleaner_fix_needs_no_new_calls(self, tmp_path):
        split = _split(n_train=1, n_valid=0)
        cache = pref.RewriteCache(tmp_path / "c.jsonl")
        for stub in pref.passages_for(split["titles"]["t0"], split["bodies"]["t0"]):
            titled = "**A title**\n\n" + bland(stub["chosen"])
            cache.put(stub["chosen"], {"rejected": titled, "reason": None, "model": "m"})
        out = pref.build_pairs(split, None, cache)
        assert out["train"] and not any("A title" in p["rejected"] for p in out["train"])

    def test_rejected_replies_are_counted_by_reason_and_left_out(self, tmp_path):
        out = pref.build_pairs(
            _split(), fake_chat(lambda p: _rest_of(p)), pref.RewriteCache(tmp_path / "c.jsonl")
        )
        assert out["train"] == [] and out["rejections"] == {"copy": out["n_called"]}


# --- preflight and staging -----------------------------------------------------------------

PAIR = {"prompt": "Continue: lead", "chosen": REST, "rejected": bland(REST)}


class TestPreflight:
    def test_a_balanced_disjoint_set_passes(self):
        other = dict(PAIR, chosen=REST + " Extra.", rejected=bland(REST + " Extra."))
        assert pref.preference_preflight([PAIR], [other])["ok"]

    def test_a_malformed_pair_fails_shape(self):
        report = pref.preference_preflight([dict(PAIR, rejected="")], [PAIR | {"chosen": "b"}])
        assert not report["checks"]["pair_shape"]["ok"]

    def test_the_same_chosen_on_both_sides_fails_disjointness(self):
        assert not pref.preference_preflight([PAIR], [PAIR])["checks"]["split_disjoint"]["ok"]

    def test_systematically_shorter_rejected_fails_length_balance(self):
        short = dict(PAIR, rejected=" ".join(bland(REST).split()[:40]))
        report = pref.preference_preflight([short] * 3, [dict(short, chosen=REST + " x")])
        assert not report["checks"]["length_balance"]["ok"]

    def test_an_empty_side_fails(self):
        assert not pref.preference_preflight([PAIR], [])["checks"]["both_sides"]["ok"]

    def test_report_renders_every_check(self):
        text = pref.render_preference_report(pref.preference_preflight([PAIR], []))
        for name in ("pair shape", "split disjoint", "length balance", "both sides"):
            assert name in text


class TestStage:
    def _stage(self, tmp_path, monkeypatch, chat, **kw):
        from tests.test_dapt import _write_corpus

        data, questions = _write_corpus(tmp_path, monkeypatch)
        return pref.stage_preference_data(
            data / "training",
            data,
            questions,
            out_dir=tmp_path / "out",
            cache_path=tmp_path / "cache.jsonl",
            chat=chat,
            **kw,
        )

    def test_writes_train_and_valid_pairs(self, tmp_path, monkeypatch):
        counts = self._stage(tmp_path, monkeypatch, good_chat())
        lines = (tmp_path / "out" / "train.jsonl").read_text().splitlines()
        assert counts["preflight_ok"] and len(lines) == counts["n_train"] > 0
        assert set(json.loads(lines[0])) == {"prompt", "chosen", "rejected"}
        assert (tmp_path / "out" / "valid.jsonl").exists()

    def test_refuses_and_writes_nothing_when_the_preflight_fails(self, tmp_path, monkeypatch):
        short = fake_chat(lambda p: " ".join(bland(_rest_of(p)).split()[:5]))
        with pytest.raises(pref.PreflightError):
            self._stage(tmp_path, monkeypatch, short)
        assert not (tmp_path / "out").exists()

    def test_never_shares_a_data_dir_with_another_objective(self):
        from training.dapt import DAPT_DIR
        from training.finetune_config import FINETUNE_DIR

        assert pref.PREFERENCE_DIR not in (FINETUNE_DIR, DAPT_DIR)
        assert pref.PREFERENCE_DIR.parent == FINETUNE_DIR
        assert pref.CACHE_PATH.parent != pref.PREFERENCE_DIR


def test_make_preference_prep_runs_this_module_with_args():
    from pathlib import Path

    makefile = (Path(__file__).resolve().parents[1] / "Makefile").read_text()
    recipe = makefile.split("\npreference-prep:", 1)[1].split("\n\n", 1)[0]
    assert "training.preference" in recipe and "$(ARGS)" in recipe


def test_cli_without_a_conductor_exits_2_and_calls_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(pref, "require_conductor", lambda **kw: False)
    assert pref.run(["--out-dir", str(tmp_path / "o"), "--cache", str(tmp_path / "c")]) == 2
    assert not (tmp_path / "o").exists()
