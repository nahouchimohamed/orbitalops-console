import numpy as np
import pytest

torch = pytest.importorskip("torch")

from vision.bands import IGNORE, MODALITIES  # noqa: E402
from vision.dataset import Chips, CropDataset, without_haze  # noqa: E402
from vision.download import parse_split  # noqa: E402
from vision.export import export  # noqa: E402
from vision.inference import WaterModel  # noqa: E402
from vision.model import WaterNet  # noqa: E402
from vision.train import best_threshold, segmentation_loss  # noqa: E402


@pytest.fixture
def chips() -> Chips:
    rng = np.random.default_rng(0)
    images = rng.random((2, 8, 96, 96), dtype=np.float32)
    labels = rng.choice([0, 1, IGNORE], size=(2, 96, 96)).astype(np.uint8)
    return Chips(["A_1", "B_2"], images, labels)


def test_split_files_yield_chip_ids():
    text = "Ghana_1_S1Hand.tif,Ghana_1_LabelHand.tif\nUSA_2_S1Hand.tif,USA_2_LabelHand.tif\n"
    assert parse_split(text) == ["Ghana_1", "USA_2"]


@pytest.mark.parametrize("modality", MODALITIES)
def test_crops_and_model_shapes(chips, modality):
    image, label = CropDataset(chips, modality, size=64)[1]
    bands = len(MODALITIES[modality])
    assert image.shape == (bands, 64, 64)
    assert label.shape == (64, 64)
    model = WaterNet(torch.zeros(bands), torch.ones(bands), pretrained=False).eval()
    assert model(image[None]).shape == (1, 1, 64, 64)


def test_crops_keep_image_and_label_aligned():
    label = np.zeros((1, 96, 96), dtype=np.uint8)
    label[0, :40, 10:50] = 1
    images = np.repeat(label[:, None].astype(np.float32) * 100, 8, axis=1)
    torch.manual_seed(0)
    dataset = CropDataset(Chips(["A_1"], images, label), "radar", size=64)
    for _ in range(20):
        image, target = dataset[0]
        assert torch.equal(image[0] > 50, target == 1)


def test_haze_removal_darkens_optical_bands_only(chips):
    clear = without_haze(chips)
    assert np.array_equal(clear.images[:, :2], chips.images[:, :2])
    assert (clear.images[:, 2:] <= chips.images[:, 2:]).all()
    assert clear.images.min() >= 0
    assert (chips.images[:, 2] - clear.images[:, 2]).max() == pytest.approx(0.075)


def test_training_crops_reach_the_darkness_of_live_water():
    """Clear sea off Jakarta had a blue reflectance of 0.01, far below the training chips."""
    images = np.full((1, 8, 64, 64), 0.09, dtype=np.float32)
    dataset = CropDataset(Chips(["A_1"], images, np.ones((1, 64, 64), np.uint8)), "optical", 64)
    torch.manual_seed(0)
    blue = [dataset[0][0][0].mean().item() for _ in range(100)]
    assert min(blue) < 0.01
    assert max(blue) > 0.08


def test_loss_ignores_unlabelled_pixels():
    label = torch.tensor([[[1, 0], [IGNORE, IGNORE]]])
    good = torch.tensor([[[[9.0, -9.0], [-9.0, 9.0]]]])
    flipped = torch.tensor([[[[9.0, -9.0], [9.0, -9.0]]]])
    assert segmentation_loss(good, label) == pytest.approx(
        segmentation_loss(flipped, label).item(), abs=1e-3
    )
    assert segmentation_loss(-good, label) > segmentation_loss(good, label) + 5


def test_best_threshold_picks_the_separating_value(chips):
    scores = np.where(chips.labels == 1, 0.55, 0.45)
    threshold, value = best_threshold(scores, chips)
    assert threshold == pytest.approx(0.45) or threshold == pytest.approx(0.5)
    assert value == pytest.approx(1.0)


def test_exported_model_matches_pytorch(tmp_path):
    bands = MODALITIES["optical"]
    model = WaterNet(torch.full((6,), 0.1), torch.full((6,), 0.1), pretrained=False)
    checkpoint = tmp_path / "optical.pt"
    torch.save(
        {
            "state": model.state_dict(),
            "modality": "optical",
            "bands": bands,
            "threshold": 0.5,
            "valid_iou": 0.0,
            "epoch": 1,
        },
        checkpoint,
    )
    target = tmp_path / "water.onnx"
    assert export(checkpoint, target, tile=64) < 1e-3
    loaded = WaterModel(target)
    assert loaded.water_mask(np.zeros((6, 100, 80), dtype=np.float32)).shape == (100, 80)
