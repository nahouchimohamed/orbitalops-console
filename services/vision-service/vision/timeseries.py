"""Compare water masks over time while accounting for clouds."""

from dataclasses import dataclass

import numpy as np

# A pixel needs this many clear looks before we say what is normal there.
MIN_LOOKS = 3


@dataclass
class DayStats:
    clear_fraction: float
    water_km2: float  # water seen that day
    total_water_km2: float  # seen water plus usual water hidden by cloud
    new_water_km2: float  # water on ground that is usually dry
    unusual: bool = False


def usual_water(water: np.ndarray, clear: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Pixels that are water in most clear looks, and pixels with enough looks to judge."""
    looks = clear.sum(axis=0)
    wet = (water & clear).sum(axis=0)
    return (wet * 2 > looks) & (looks > 0), looks >= MIN_LOOKS


def new_water(water: np.ndarray, clear: np.ndarray) -> np.ndarray:
    """Per-day mask of water where the ground is usually dry."""
    usual, known = usual_water(water, clear)
    return water & clear & known & ~usual


def flag_unusual(values: np.ndarray, score: float = 3.5, min_change: float = 0.05) -> np.ndarray:
    """Robust outlier test on the median absolute deviation.

    A minimum relative change stops tiny wobbles from being flagged in a very stable series.
    """
    if len(values) < 5:
        return np.zeros(len(values), dtype=bool)
    median = np.median(values)
    distance = np.abs(values - median)
    spread = 1.4826 * np.median(distance)
    return (distance > score * spread) & (distance > min_change * max(median, 1e-9))


def summarize(
    water: np.ndarray, clear: np.ndarray, inside: np.ndarray, fresh: np.ndarray, pixel_km2: float
) -> list[DayStats]:
    """Statistics for a stack of daily masks; clear and water are already limited to the area."""
    usual, _ = usual_water(water, clear)
    days = [
        DayStats(
            clear_fraction=float(day_clear.sum() / inside.sum()),
            water_km2=float((day_water & day_clear).sum() * pixel_km2),
            total_water_km2=float(np.where(day_clear, day_water, usual).sum() * pixel_km2),
            new_water_km2=float(day_fresh.sum() * pixel_km2),
        )
        for day_water, day_clear, day_fresh in zip(water, clear, fresh, strict=True)
    ]
    flags = flag_unusual(np.array([day.total_water_km2 for day in days]))
    for day, flag in zip(days, flags, strict=True):
        day.unusual = bool(flag)
    return days
