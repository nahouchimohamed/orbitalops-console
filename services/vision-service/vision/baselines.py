"""Classical water detectors that the networks have to beat."""

import numpy as np

from vision.bands import MODALITIES

STACK = MODALITIES["fusion"]


def normalized_difference(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    total = a + b
    return np.divide(a - b, total, out=np.zeros_like(total), where=np.abs(total) > 1e-6)


def ndwi(image: np.ndarray) -> np.ndarray:
    """Green against near infrared (McFeeters)."""
    return normalized_difference(image[STACK.index("B03")], image[STACK.index("B08")])


def mndwi(image: np.ndarray) -> np.ndarray:
    """Green against shortwave infrared (Xu), less confused by buildings."""
    return normalized_difference(image[STACK.index("B03")], image[STACK.index("B11")])


def otsu_threshold(values: np.ndarray, bins: int = 256) -> float:
    """Threshold that maximises the variance between the two classes."""
    histogram, edges = np.histogram(values, bins=bins)
    centers = (edges[:-1] + edges[1:]) / 2
    below = np.cumsum(histogram)
    above = below[-1] - below
    weighted = np.cumsum(histogram * centers)
    with np.errstate(divide="ignore", invalid="ignore"):
        gap = weighted / below - (weighted[-1] - weighted) / above
        variance = np.nan_to_num(below * above * gap**2)
    return float(edges[int(np.argmax(variance)) + 1])


def otsu_radar(image: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Calm water reflects radar away from the sensor, so it is the dark class."""
    vv = image[STACK.index("VV")]
    if not valid.any():
        return np.zeros(vv.shape, dtype=bool)
    return vv < otsu_threshold(vv[valid])
