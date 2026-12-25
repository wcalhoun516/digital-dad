"""LoRA training with early stopping: keep the best held-out weights, stop when they stall.

**Why this exists.** ``mlx_lm.lora`` trains for a fixed ``iters`` and keeps the *last*
weights. On 2026-12-24 that kept an adapter that had been overfitting for 1,650 steps:
validation loss bottomed at step 350 (2.869) and ended at 4.158, and on the fixed held-out
set the step-2000 adapter scored 1.247 bits/byte against 0.946 for the step-350 weights.

What changes, against plain ``mlx_lm.lora --config <yaml>``:

* **Every evaluation scores the whole validation set** (``val_batches = -1``). The YAML's
  ``val_batches: 12`` draws a different random 12 passages each time, which moved the loss
  by ±0.2 between evaluations — enough to stop on noise, or to keep a lucky draw.
* **The best weights are snapshotted when they are measured.** mlx evaluates *before* the
  optimizer step of iteration N, so ``"Iter 350: Val loss"`` scores the weights after step
  349, while ``0000350_adapters.safetensors`` is saved after step 350. The callback saves
  the exact weights that were scored, to ``best_adapters.safetensors``.
* **Training stops after ``patience`` evaluations without an improvement of at least
  ``min_delta``.** ``iters`` is now a cap, not a target.
* **The best weights become ``adapters.safetensors``**, the file every consumer loads, and
  ``early_stop.json`` records the best step and the whole validation curve.

Caveat: the validation set is the held-out split, which is also the fixed evaluation set
(``data/finetune_run/fixed_eval``). Choosing a checkpoint on it makes a later test on the
same set slightly optimistic; a separate selection split would remove that.

Run directly, or through ``make retrain`` (which uses this by default)::

    .venv/bin/python -m training.early_stop --config data/finetune_run/gemma4_lora_long.yaml
"""

import argparse
import json
import shutil
import sys
import types
from collections.abc import Callable
from pathlib import Path

DEFAULT_PATIENCE = 4          # evaluations, i.e. 200 steps at steps_per_eval = 50
DEFAULT_MIN_DELTA = 0.01      # nats/token; smaller moves are not progress
DEFAULT_VAL_BATCHES = -1      # the whole validation set, every time

BEST_FILE = "best_adapters.safetensors"
ADAPTER_FILE = "adapters.safetensors"
SUMMARY_FILE = "early_stop.json"


class EarlyStop(Exception):
    """Raised from the validation callback to end training; caught by ``run``."""


class EarlyStopper:
    """Track the best validation loss and decide when waiting longer is pointless. Pure."""

    def __init__(self, patience: int = DEFAULT_PATIENCE, min_delta: float = DEFAULT_MIN_DELTA):
        if patience < 1:
            raise ValueError(f"patience must be at least 1, got {patience}")
        self.patience = patience
        self.min_delta = min_delta
        self.best_loss: float | None = None
        self.best_iteration: int | None = None
        self.waited = 0
        self.history: list[tuple[int, float]] = []

    def observe(self, iteration: int, loss: float) -> str:
        """Record one evaluation. Returns ``"improved"``, ``"wait"`` or ``"stop"``."""
        self.history.append((iteration, loss))
        if self.best_loss is None or loss < self.best_loss - self.min_delta:
            self.best_loss, self.best_iteration, self.waited = loss, iteration, 0
            return "improved"
        self.waited += 1
        return "stop" if self.waited >= self.patience else "wait"


class EarlyStoppingCallback:
    """mlx_lm ``TrainingCallback`` (duck-typed, so this module imports without mlx).

    ``save(path)`` writes the model's current trainable weights to ``path``; it is injected
    so the logic is testable without a model.
    """

    def __init__(self, stopper: EarlyStopper, adapter_dir: Path, save: Callable[[Path], None]):
        self.stopper = stopper
        self.adapter_dir = Path(adapter_dir)
        self.save = save

    def on_train_loss_report(self, train_info: dict) -> None:
        pass

    def on_val_loss_report(self, val_info: dict) -> None:
        # mlx reports ``iteration`` as the number of optimizer steps already taken.
        iteration, loss = int(val_info["iteration"]), float(val_info["val_loss"])
        verdict = self.stopper.observe(iteration, loss)
        if verdict == "improved":
            self.save(self.adapter_dir / BEST_FILE)
            print(f"  early-stop: new best val {loss:.3f} after step {iteration} "
                  f"-> {BEST_FILE}", flush=True)
        else:
            print(f"  early-stop: no improvement ({self.stopper.waited}/"
                  f"{self.stopper.patience}); best {self.stopper.best_loss:.3f} "
                  f"after step {self.stopper.best_iteration}", flush=True)
        write_summary(self.adapter_dir, self.stopper, stopped_early=verdict == "stop")
        if verdict == "stop":
            raise EarlyStop(f"no improvement in {self.stopper.patience} evaluations")


def write_summary(adapter_dir: Path, stopper: EarlyStopper, *, stopped_early: bool) -> None:
    Path(adapter_dir).mkdir(parents=True, exist_ok=True)
    (Path(adapter_dir) / SUMMARY_FILE).write_text(json.dumps({
        "best_iteration": stopper.best_iteration,
        "best_val_loss": stopper.best_loss,
        "patience": stopper.patience,
        "min_delta": stopper.min_delta,
        "stopped_early": stopped_early,
        "history": [list(h) for h in stopper.history],
    }, indent=2) + "\n")


def finalize(adapter_dir: Path, *, stopped_early: bool | None = None) -> bool:
    """Install the best snapshot as ``adapters.safetensors``. False if there is none."""
    adapter_dir = Path(adapter_dir)
    best = adapter_dir / BEST_FILE
    if stopped_early is not None and (adapter_dir / SUMMARY_FILE).exists():
        summary = json.loads((adapter_dir / SUMMARY_FILE).read_text())
        summary["stopped_early"] = stopped_early
        (adapter_dir / SUMMARY_FILE).write_text(json.dumps(summary, indent=2) + "\n")
    if not best.exists():
        return False
    shutil.copyfile(best, adapter_dir / ADAPTER_FILE)
    return True


# --- arguments -------------------------------------------------------------------

def _own_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m training.early_stop",
        description="mlx_lm.lora with early stopping. Any other mlx_lm.lora flag passes "
        "through; the YAML given with --config supplies the rest.",
    )
    p.add_argument("--patience", type=int, default=DEFAULT_PATIENCE,
                   help="evaluations without improvement before stopping "
                   f"(default {DEFAULT_PATIENCE})")
    p.add_argument("--min-delta", type=float, default=DEFAULT_MIN_DELTA,
                   help=f"smallest loss drop that counts (default {DEFAULT_MIN_DELTA})")
    p.add_argument("--val-batches", type=int, default=DEFAULT_VAL_BATCHES,
                   help="validation batches per evaluation; -1 = the whole set (default), "
                   "overriding the YAML")
    p.add_argument("--steps-per-eval", type=int, default=None,
                   help="evaluation interval in steps (default: the YAML's)")
    return p


def resolve_args(argv: list[str]) -> tuple[types.SimpleNamespace, argparse.Namespace]:
    """mlx_lm.lora's own precedence (CLI > YAML > its defaults), then ours on top."""
    import yaml
    from mlx_lm.lora import CONFIG_DEFAULTS, build_parser, yaml_loader

    opts, rest = _own_parser().parse_known_args(argv)
    args = vars(build_parser().parse_args(rest))
    if args.get("config"):
        with open(args["config"]) as fh:
            for k, v in (yaml.load(fh, yaml_loader) or {}).items():
                if args.get(k) is None:
                    args[k] = v
    for k, v in CONFIG_DEFAULTS.items():
        if args.get(k) is None:
            args[k] = v
    args["train"] = True
    args["val_batches"] = opts.val_batches
    if opts.steps_per_eval is not None:
        args["steps_per_eval"] = opts.steps_per_eval
    return types.SimpleNamespace(**args), opts


# --- the run ---------------------------------------------------------------------

def _mlx_trainer(args, callback) -> None:
    """Load the model and data and train, exactly as ``mlx_lm.lora.run`` does.

    Not ``run`` itself: it replaces any callback it is given with its reporting callbacks.
    """
    import mlx.core as mx
    import numpy as np
    from mlx.utils import tree_flatten
    from mlx_lm.lora import load, load_dataset, train_model

    np.random.seed(args.seed)
    model, tokenizer = load(args.model, tokenizer_config={"trust_remote_code": True})
    train_set, valid_set, _ = load_dataset(args, tokenizer)
    if not len(valid_set):
        raise SystemExit("early stopping needs a validation set (valid.jsonl)")

    def save(path: Path) -> None:
        mx.save_safetensors(str(path), dict(tree_flatten(model.trainable_parameters())))

    callback.save = save
    train_model(args, model, train_set, valid_set, callback)


def run(args, opts, trainer: Callable = _mlx_trainer) -> int:
    adapter_dir = Path(args.adapter_path)
    adapter_dir.mkdir(parents=True, exist_ok=True)
    # A previous run's best file cannot leak in: mlx evaluates before step 1, and that
    # first report is always an improvement, so it overwrites the snapshot straight away.
    stopper = EarlyStopper(opts.patience, opts.min_delta)
    callback = EarlyStoppingCallback(stopper, adapter_dir, save=lambda path: None)

    print(f"Early stopping: eval every {getattr(args, 'steps_per_eval', '?')} steps on "
          f"{'the whole validation set' if getattr(args, 'val_batches', -1) == -1 else f'{args.val_batches} batches'}, "
          f"patience {opts.patience}, min_delta {opts.min_delta}, "
          f"cap {getattr(args, 'iters', '?')} steps", flush=True)
    stopped_early = False
    try:
        trainer(args, callback)
    except EarlyStop as stop:
        stopped_early = True
        print(f"\nStopped early: {stop}.", flush=True)

    if finalize(adapter_dir, stopped_early=stopped_early):
        print(f"Kept the best weights (val {stopper.best_loss} after step "
              f"{stopper.best_iteration}) as {adapter_dir / ADAPTER_FILE}; "
              f"curve in {adapter_dir / SUMMARY_FILE}.")
    else:
        print("No validation snapshot was taken; the adapter is the last weights.")
    return 0


def main(argv: list[str] | None = None) -> int:
    args, opts = resolve_args(sys.argv[1:] if argv is None else argv)
    return run(args, opts)


if __name__ == "__main__":
    sys.exit(main())
