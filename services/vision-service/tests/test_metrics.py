import numpy as np
import pytest

from vision.bands import IGNORE
from vision.baselines import ndwi, otsu_radar, otsu_threshold
from vision.metrics import bootstrap, bootstrap_gain, confusion, f1, iou


def test_confusion_ignores_unlabelled_pixels():
    label = np.array([[1, 1, 0], [0, IGNORE, 1]], dtype=np.uint8)
    prediction = np.array([[1, 0, 1], [0, 1, 1]], dtype=bool)
    assert confusion(prediction, label).tolist() == [2, 1, 1]


def test_iou_and_f1_by_hand():
    counts = np.array([2, 1, 1])
    assert iou(counts) == pytest.approx(0.5)
    assert f1(counts) == pytest.approx(4 / 6)


def test_bootstrap_interval_contains_the_estimate_and_is_repeatable():
    rng = np.random.default_rng(1)
    counts = rng.integers(50, 200, size=(40, 3))
    first, second = bootstrap(counts, iou), bootstrap(counts, iou)
    assert first == second
    assert first.low < first.value < first.high


def test_bootstrap_gain_is_zero_against_itself():
    counts = np.random.default_rng(2).integers(1, 90, size=(20, 3))
    gain = bootstrap_gain(counts, counts, iou)
    assert (gain.value, gain.low, gain.high) == (0, 0, 0)


def test_otsu_separates_two_groups():
    rng = np.random.default_rng(3)
    values = np.concatenate([rng.normal(-20, 1, 4000), rng.normal(-8, 1, 6000)])
    assert -17 < otsu_threshold(values) < -11


def test_baselines_find_water():
    image = np.zeros((8, 4, 4), dtype=np.float32)
    image[0] = -8
    image[0, :2] = -20
    image[3] = 0.1  # green
    image[5] = 0.3  # near infrared
    image[5, :2] = 0.02
    expected = np.zeros((4, 4), dtype=bool)
    expected[:2] = True
    assert (ndwi(image) > 0).tolist() == expected.tolist()
    assert otsu_radar(image, np.ones((4, 4), dtype=bool)).tolist() == expected.tolist()
