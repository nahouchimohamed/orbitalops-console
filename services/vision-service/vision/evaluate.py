"""Score trained models and classical baselines on the held-out splits."""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from vision.bands import IGNORE, MODALITIES
from vision.baselines import mndwi, ndwi, otsu_radar
from vision.dataset import Chips, load_split, without_haze
from vision.export import load_checkpoint
from vision.metrics import bootstrap, bootstrap_gain, f1, iou
from vision.train import best_threshold, chip_counts, predict

INDEX_THRESHOLDS = np.round(np.arange(-0.5, 0.51, 0.02), 2)
HAZE_REMOVED = "_haze_removed"
BASELINES = ("ndwi", "mndwi", "otsu_radar")


def index_scores(chips: Chips, index) -> np.ndarray:
    return np.stack([index(image) for image in chips.images])


def baseline_masks(valid: Chips, splits: dict[str, Chips]) -> tuple[dict, dict]:
    """Masks per method and split.

    Index thresholds are tuned on validation chips with the same kind of reflectance as the
    split, which gives the baselines their best chance. The networks use one threshold for both.
    """
    tuning = {False: valid, True: without_haze(valid)}
    masks: dict[str, dict[str, np.ndarray]] = {}
    thresholds = {}
    for name, index in (("ndwi", ndwi), ("mndwi", mndwi)):
        cuts = {
            clear: best_threshold(index_scores(chips, index), chips, INDEX_THRESHOLDS)[0]
            for clear, chips in tuning.items()
        }
        thresholds[name], thresholds[name + HAZE_REMOVED] = cuts[False], cuts[True]
        masks[name] = {
            split: index_scores(chips, index) > cuts[split.endswith(HAZE_REMOVED)]
            for split, chips in splits.items()
        }
    masks["otsu_radar"] = {
        split: np.stack(
            [otsu_radar(x, y != IGNORE) for x, y in zip(c.images, c.labels, strict=True)]
        )
        for split, c in splits.items()
    }
    return masks, thresholds


def score(masks: dict, splits: dict[str, Chips]) -> dict:
    results = {}
    for split, chips in splits.items():
        counts = {name: chip_counts(by_split[split], chips) for name, by_split in masks.items()}
        strongest = max(BASELINES, key=lambda name: float(iou(counts[name].sum(axis=0))))
        results[split] = {
            "chips": len(chips.names),
            "strongest_baseline": strongest,
            "methods": {
                name: {
                    "iou": bootstrap(c, iou).as_dict(),
                    "f1": bootstrap(c, f1).as_dict(),
                    "iou_gain_over_baseline": bootstrap_gain(c, counts[strongest], iou).as_dict(),
                }
                for name, c in counts.items()
            },
        }
    return results


def failure_figure(chips: Chips, masks: np.ndarray, path: Path, rows: int = 4) -> list[str]:
    """Plot the chips with the most wrong pixels: image, label, prediction and errors."""
    counts = chip_counts(masks, chips)
    worst = np.argsort(-(counts[:, 1] + counts[:, 2]))[:rows]
    red, green, blue = (MODALITIES["fusion"].index(b) for b in ("B04", "B03", "B02"))
    figure, axes = plt.subplots(rows, 4, figsize=(11, 2.8 * rows))
    for axis, title in zip(axes[0], ("Image", "Label", "Prediction", "Errors"), strict=True):
        axis.set_title(title)
    for axis_row, chip in zip(axes, worst, strict=True):
        rgb = np.moveaxis(chips.images[chip][[red, green, blue]], 0, -1)
        label, mask = chips.labels[chip], masks[chip]
        known = label != IGNORE
        errors = np.full((*label.shape, 3), 0.92)
        errors[(label == 1) & mask] = (0.24, 0.52, 0.78)
        errors[known & (label == 0) & mask] = (0.85, 0.33, 0.1)
        errors[(label == 1) & ~mask] = (0.93, 0.69, 0.13)
        errors[~known] = 0.6
        axis_row[0].imshow(np.clip(rgb / 0.3, 0, 1))
        axis_row[1].imshow(np.where(known, label, np.nan), cmap="Blues", vmin=0, vmax=1.3)
        axis_row[2].imshow(mask, cmap="Blues", vmin=0, vmax=1.3)
        axis_row[3].imshow(errors)
        axis_row[0].set_ylabel(
            f"{chips.names[chip]}\nIoU {float(iou(counts[chip])):.2f}", fontsize=8
        )
        for axis in axis_row:
            axis.set_xticks([])
            axis.set_yticks([])
    figure.text(0.5, 0.005, "Errors: blue correct, orange false water, yellow missed", ha="center")
    figure.tight_layout(rect=(0, 0.02, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=80, pil_kwargs={"quality": 85})
    plt.close(figure)
    return [chips.names[i] for i in worst]


def evaluate(data: Path, runs: Path, report: Path, figure: Path) -> dict:
    valid = load_split(data, "valid")
    splits = {name: load_split(data, name) for name in ("test", "bolivia")}
    splits |= {name + HAZE_REMOVED: without_haze(chips) for name, chips in splits.items()}
    masks, thresholds = baseline_masks(valid, splits)
    for modality in MODALITIES:
        checkpoint = runs / f"{modality}.pt"
        if not checkpoint.exists():
            print(f"skipping {modality}, no checkpoint")
            continue
        model, info = load_checkpoint(checkpoint)
        thresholds[modality] = info["threshold"]
        masks[modality] = {
            split: predict(model, chips, modality) > info["threshold"]
            for split, chips in splits.items()
        }
    results = {"thresholds": thresholds, "splits": score(masks, splits)}
    if "optical" in masks:
        results["worst_optical_chips"] = failure_figure(
            splits["test"], masks["optical"]["test"], figure
        )
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(results, indent=2) + "\n")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data/sen1floods11"))
    parser.add_argument("--runs", type=Path, default=Path("runs"))
    parser.add_argument("--report", type=Path, default=Path("reports/metrics.json"))
    parser.add_argument("--figure", type=Path, default=Path("reports/failures.jpg"))
    args = parser.parse_args()
    outcome = evaluate(args.data, args.runs, args.report, args.figure)
    for split, result in outcome["splits"].items():
        for name, row in result["methods"].items():
            print(split, name, "IoU", row["iou"], "F1", row["f1"]["value"])
