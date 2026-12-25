"""Tests for training/early_stop.py — stop LoRA when held-out loss stops improving.

The 2026-12-24 run bottomed at step 350 (val 2.869) and climbed to 4.158 by step 2000, and
the adapter it kept was the step-2000 one: 1.247 bits/byte on the fixed held-out set
against 0.946 for the step-350 weights. These tests pin the three behaviours that would
have prevented that: keep the best-scoring weights, stop after `patience` evaluations
without improvement, and score every evaluation on the whole validation set.

Nothing here loads a model: the save function and the trainer are injected.
"""

import json
from types import SimpleNamespace

import pytest

from training import early_stop as es

# --- the stopper -----------------------------------------------------------------

def test_first_evaluation_is_always_the_best_so_far():
    s = es.EarlyStopper(patience=3)
    assert s.observe(0, 4.5) == "improved"
    assert (s.best_iteration, s.best_loss) == (0, 4.5)


def test_a_lower_loss_is_an_improvement_and_resets_the_wait():
    s = es.EarlyStopper(patience=3)
    s.observe(0, 4.5)
    s.observe(50, 4.6)
    assert s.waited == 1
    assert s.observe(100, 4.0) == "improved"
    assert (s.best_iteration, s.best_loss, s.waited) == (100, 4.0, 0)


def test_stops_after_patience_evaluations_without_improvement():
    s = es.EarlyStopper(patience=3)
    s.observe(0, 3.0)
    assert [s.observe(i, 3.1) for i in (50, 100, 150)] == ["wait", "wait", "stop"]
    assert s.best_iteration == 0


def test_an_improvement_smaller_than_min_delta_does_not_count():
    s = es.EarlyStopper(patience=2, min_delta=0.01)
    s.observe(0, 3.000)
    assert s.observe(50, 2.995) == "wait"        # 0.005 better: noise, not progress
    assert s.best_loss == 3.000
    assert s.observe(100, 2.980) == "improved"   # 0.020 better


def test_history_keeps_every_evaluation_for_the_log():
    s = es.EarlyStopper(patience=5)
    for it, loss in [(0, 4.0), (50, 3.0), (100, 3.5)]:
        s.observe(it, loss)
    assert s.history == [(0, 4.0), (50, 3.0), (100, 3.5)]


def test_the_last_run_would_have_kept_step_350():
    """Replay the 2026-12-24 curve (12-batch val, so noisy): best is 350, stop by 550."""
    curve = [(300, 3.126), (350, 2.869), (400, 3.095), (450, 2.921), (500, 3.065),
             (550, 3.021), (600, 3.2)]
    s = es.EarlyStopper(patience=4, min_delta=0.01)
    verdicts = [s.observe(it, loss) for it, loss in curve]
    assert s.best_iteration == 350
    assert verdicts.index("stop") == 5           # the 550 evaluation, 4 after the best


@pytest.mark.parametrize("bad", [0, -1])
def test_patience_must_be_positive(bad):
    with pytest.raises(ValueError):
        es.EarlyStopper(patience=bad)


# --- the callback ----------------------------------------------------------------

def make_callback(tmp_path, patience=2, saved=None):
    saved = [] if saved is None else saved
    stopper = es.EarlyStopper(patience=patience)
    return es.EarlyStoppingCallback(
        stopper, tmp_path, save=lambda path: saved.append(path)
    ), saved


def test_callback_snapshots_the_weights_on_each_improvement(tmp_path):
    cb, saved = make_callback(tmp_path)
    cb.on_val_loss_report({"iteration": 0, "val_loss": 4.0})
    cb.on_val_loss_report({"iteration": 50, "val_loss": 3.0})
    assert saved == [tmp_path / es.BEST_FILE, tmp_path / es.BEST_FILE]


def test_callback_does_not_save_when_loss_gets_worse(tmp_path):
    cb, saved = make_callback(tmp_path)
    cb.on_val_loss_report({"iteration": 0, "val_loss": 3.0})
    cb.on_val_loss_report({"iteration": 50, "val_loss": 3.5})
    assert len(saved) == 1


def test_callback_raises_to_stop_training_when_patience_runs_out(tmp_path):
    cb, _ = make_callback(tmp_path, patience=2)
    cb.on_val_loss_report({"iteration": 0, "val_loss": 3.0})
    cb.on_val_loss_report({"iteration": 50, "val_loss": 3.1})
    with pytest.raises(es.EarlyStop):
        cb.on_val_loss_report({"iteration": 100, "val_loss": 3.2})


def test_callback_records_the_summary_after_every_evaluation(tmp_path):
    """Written each time, so a crash or a kill still leaves which step was best."""
    cb, _ = make_callback(tmp_path, patience=5)
    cb.on_val_loss_report({"iteration": 0, "val_loss": 4.0})
    cb.on_val_loss_report({"iteration": 50, "val_loss": 3.0})
    summary = json.loads((tmp_path / es.SUMMARY_FILE).read_text())
    assert summary["best_iteration"] == 50
    assert summary["best_val_loss"] == 3.0
    assert summary["history"] == [[0, 4.0], [50, 3.0]]
    assert summary["stopped_early"] is False


# --- finishing up ----------------------------------------------------------------

def test_finalize_installs_the_best_weights_as_the_adapter(tmp_path):
    (tmp_path / "adapters.safetensors").write_bytes(b"final-overfit")
    (tmp_path / es.BEST_FILE).write_bytes(b"best")
    assert es.finalize(tmp_path) is True
    assert (tmp_path / "adapters.safetensors").read_bytes() == b"best"
    assert (tmp_path / es.BEST_FILE).read_bytes() == b"best"     # kept, not moved


def test_finalize_leaves_the_adapter_alone_without_a_best_snapshot(tmp_path):
    (tmp_path / "adapters.safetensors").write_bytes(b"final")
    assert es.finalize(tmp_path) is False
    assert (tmp_path / "adapters.safetensors").read_bytes() == b"final"


def test_finalize_marks_whether_training_stopped_early(tmp_path):
    (tmp_path / es.BEST_FILE).write_bytes(b"best")
    (tmp_path / es.SUMMARY_FILE).write_text(json.dumps({"best_iteration": 50}))
    es.finalize(tmp_path, stopped_early=True)
    assert json.loads((tmp_path / es.SUMMARY_FILE).read_text())["stopped_early"] is True


# --- arguments -------------------------------------------------------------------
# Parsing borrows mlx_lm's own parser and defaults, so these need mlx_lm (Apple silicon
# only); CI on Linux skips them, and the run tests below build their args by hand.

def write_config(tmp_path, extra=""):
    cfg = tmp_path / "c.yaml"
    cfg.write_text(
        'model: "org/m"\ntrain: true\ndata: "d"\nadapter_path: "a"\n'
        "iters: 2000\nsteps_per_eval: 50\nval_batches: 12\n" + extra
    )
    return cfg


def test_args_come_from_the_yaml_config(tmp_path):
    pytest.importorskip("mlx_lm")
    args, opts = es.resolve_args(["--config", str(write_config(tmp_path))])
    assert (args.model, args.iters, args.steps_per_eval) == ("org/m", 2000, 50)
    assert (opts.patience, opts.min_delta) == (es.DEFAULT_PATIENCE, es.DEFAULT_MIN_DELTA)


def test_validation_uses_the_whole_set_by_default(tmp_path):
    pytest.importorskip("mlx_lm")
    """A random 12-passage sample moved ±0.2 between evaluations — too noisy to stop on."""
    args, _ = es.resolve_args(["--config", str(write_config(tmp_path))])
    assert args.val_batches == -1


def test_cli_flags_override_the_config(tmp_path):
    pytest.importorskip("mlx_lm")
    args, opts = es.resolve_args([
        "--config", str(write_config(tmp_path)), "--patience", "6", "--min-delta", "0.05",
        "--val-batches", "24", "--steps-per-eval", "100",
    ])
    assert (opts.patience, opts.min_delta) == (6, 0.05)
    assert (args.val_batches, args.steps_per_eval) == (24, 100)


def test_mlx_defaults_fill_what_the_config_leaves_out(tmp_path):
    pytest.importorskip("mlx_lm")
    args, _ = es.resolve_args(["--config", str(write_config(tmp_path))])
    assert args.optimizer == "adam"          # an mlx_lm CONFIG_DEFAULTS value
    assert args.train is True


# --- the run ---------------------------------------------------------------------

def run_args(adapter):
    return (SimpleNamespace(adapter_path=str(adapter), seed=0),
            SimpleNamespace(patience=4, min_delta=0.01))

def fake_trainer(curve, adapter, stop_raises=True):
    """Stand in for mlx: install the weight saver, report each loss, write final weights.

    Each saved snapshot records which step it was, so a test can see *which* weights won.
    """
    def trainer(args, callback):
        step = {"now": 0}
        callback.save = lambda path: path.write_text(f"weights@{step['now']}")
        for it, loss in curve:
            step["now"] = it
            callback.on_val_loss_report({"iteration": it, "val_loss": loss})
        (adapter / "adapters.safetensors").write_text(f"weights@{curve[-1][0]}")
    return trainer


def test_run_keeps_the_best_weights_after_an_early_stop(tmp_path):
    adapter = tmp_path / "a"
    curve = [(0, 4.5), (50, 3.0), (100, 3.4), (150, 3.5), (200, 3.6), (250, 3.7)]
    args, opts = run_args(adapter)                       # patience 4
    assert es.run(args, opts, trainer=fake_trainer(curve, adapter)) == 0
    assert (adapter / "adapters.safetensors").read_text() == "weights@50"
    summary = json.loads((adapter / es.SUMMARY_FILE).read_text())
    assert summary["stopped_early"] is True
    assert summary["best_iteration"] == 50
    assert summary["history"][-1] == [250, 3.7]          # stopped at the 4th miss


def test_run_keeps_the_best_weights_when_it_reaches_the_iteration_cap(tmp_path):
    adapter = tmp_path / "a"
    curve = [(0, 4.5), (50, 3.0), (100, 3.2)]
    args, opts = run_args(adapter)
    assert es.run(args, opts, trainer=fake_trainer(curve, adapter)) == 0
    assert (adapter / "adapters.safetensors").read_text() == "weights@50"
    assert json.loads((adapter / es.SUMMARY_FILE).read_text())["stopped_early"] is False


def test_a_stale_best_file_from_an_earlier_run_is_replaced(tmp_path):
    adapter = tmp_path / "a"
    adapter.mkdir()
    (adapter / es.BEST_FILE).write_text("weights-from-last-month")
    args, opts = run_args(adapter)
    es.run(args, opts, trainer=fake_trainer([(0, 4.0), (50, 4.5)], adapter))
    assert (adapter / "adapters.safetensors").read_text() == "weights@0"


def test_a_real_training_failure_is_not_swallowed(tmp_path):
    args, opts = run_args(tmp_path / "a")

    def trainer(args, callback):
        raise RuntimeError("out of memory")

    with pytest.raises(RuntimeError):
        es.run(args, opts, trainer=trainer)
