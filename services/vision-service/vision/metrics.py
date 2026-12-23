"""Segmentation metrics with chip-level bootstrap confidence intervals."""

from dataclasses import dataclass

import numpy as np

from vision.bands import IGNORE


def confusion(prediction: np.ndarray, label: np.ndarray) -> np.ndarray:
    """True positives, false positives and false negatives for water in one chip."""
    valid = label != IGNORE
    predicted, actual = prediction[valid].astype(bool), label[valid] == 1
    return np.array(
        [(predicted & actual).sum(), (predicted & ~actual).sum(), (~predicted & actual).sum()],
        dtype=np.int64,
    )


def iou(counts: np.ndarray) -> np.ndarray:
    counts = np.asarray(counts, dtype=np.float64)
    return counts[..., 0] / np.maximum(counts.sum(axis=-1), 1)


def f1(counts: np.ndarray) -> np.ndarray:
    counts = np.asarray(counts, dtype=np.float64)
    denominator = 2 * counts[..., 0] + counts[..., 1] + counts[..., 2]
    return 2 * counts[..., 0] / np.maximum(denominator, 1)


@dataclass
class Interval:
    value: float
    low: float
    high: float

    def as_dict(self) -> dict[str, float]:
        return {k: round(float(v), 4) for k, v in vars(self).items()}


def resample(chips: int, draws: int, seed: int) -> np.ndarray:
    return np.random.default_rng(seed).integers(0, chips, size=(draws, chips))


def bootstrap(counts: np.ndarray, metric, draws: int = 2000, seed: int = 0) -> Interval:
    """Pool pixels over chips and resample whole chips, since pixels are not independent."""
    samples = metric(counts[resample(len(counts), draws, seed)].sum(axis=1))
    low, high = np.percentile(samples, [2.5, 97.5])
    return Interval(float(metric(counts.sum(axis=0))), float(low), float(high))


def bootstrap_gain(
    counts: np.ndarray, reference: np.ndarray, metric, draws: int = 2000, seed: int = 0
) -> Interval:
    """Paired difference between two methods scored on the same chips."""
    picks = resample(len(counts), draws, seed)
    samples = metric(counts[picks].sum(axis=1)) - metric(reference[picks].sum(axis=1))
    low, high = np.percentile(samples, [2.5, 97.5])
    value = metric(counts.sum(axis=0)) - metric(reference.sum(axis=0))
    return Interval(float(value), float(low), float(high))
