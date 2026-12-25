"""Load Sen1Floods11 chips into memory and cut augmented training crops."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio
import torch
from torch.utils.data import Dataset

from vision.bands import (
    HAZE,
    IGNORE,
    RADAR,
    REFLECTANCE_SCALE,
    SEN1FLOODS11_OPTICAL_INDEX,
    channel_indices,
)
from vision.download import parse_split


@dataclass
class Chips:
    names: list[str]
    images: np.ndarray  # chips, channels (radar then optical), height, width
    labels: np.ndarray  # 0 land, 1 water, IGNORE unlabelled


def read_chip(root: Path, name: str) -> tuple[np.ndarray, np.ndarray]:
    with rasterio.open(root / "S1Hand" / f"{name}_S1Hand.tif") as src:
        radar = src.read().astype(np.float32)
    with rasterio.open(root / "S2Hand" / f"{name}_S2Hand.tif") as src:
        optical = src.read([i + 1 for i in SEN1FLOODS11_OPTICAL_INDEX]).astype(np.float32)
    with rasterio.open(root / "LabelHand" / f"{name}_LabelHand.tif") as src:
        raw = src.read(1)

    image = np.concatenate([radar, optical / REFLECTANCE_SCALE])
    label = np.where(raw < 0, IGNORE, raw).astype(np.uint8)
    # A pixel with no radar return cannot be judged fairly by every model.
    label[~np.isfinite(radar).all(axis=0)] = IGNORE
    image[~np.isfinite(image)] = 0.0
    return image, label


def load_split(root: Path, split: str) -> Chips:
    names = parse_split((root / "splits" / f"{split}.csv").read_text())
    with ThreadPoolExecutor(8) as pool:
        pairs = list(pool.map(lambda name: read_chip(root, name), names))
    return Chips(names, np.stack([p[0] for p in pairs]), np.stack([p[1] for p in pairs]))


def without_haze(chips: Chips) -> Chips:
    """Imitate the surface reflectance that the live service reads."""
    images = chips.images.copy()
    haze = np.array(HAZE, dtype=np.float32)[:, None, None]
    images[:, len(RADAR) :] = (images[:, len(RADAR) :] - haze).clip(min=0)
    return Chips(chips.names, images, chips.labels)


def channel_stats(chips: Chips) -> tuple[np.ndarray, np.ndarray]:
    """Mean and standard deviation of each channel over labelled pixels."""
    pixels = np.moveaxis(chips.images, 1, 0)[:, chips.labels != IGNORE].astype(np.float64)
    return pixels.mean(axis=1).astype(np.float32), pixels.std(axis=1).astype(np.float32)


class CropDataset(Dataset):
    """Random crops with flips, rotations and radiometric jitter.

    Removing a random amount of haze matters for live use. Without it the network learns that
    water is never very dark and misses clear sea in atmospherically corrected images.
    """

    def __init__(self, chips: Chips, modality: str, size: int = 256, repeats: int = 2):
        self.chips = chips
        self.channels = channel_indices(modality)
        self.size = size
        self.repeats = repeats

    def __len__(self) -> int:
        return len(self.chips.names) * self.repeats

    def __getitem__(self, index: int) -> tuple[torch.Tensor, torch.Tensor]:
        chip = index % len(self.chips.names)
        height, width = self.chips.labels.shape[1:]
        top = int(torch.randint(height - self.size + 1, ()))
        left = int(torch.randint(width - self.size + 1, ()))
        window = np.s_[..., top : top + self.size, left : left + self.size]

        image = torch.from_numpy(self.chips.images[chip][window].copy())
        label = torch.from_numpy(self.chips.labels[chip][window].copy()).long()
        image = self._jitter(image)[self.channels]

        turns = int(torch.randint(4, ()))
        image, label = torch.rot90(image, turns, (-2, -1)), torch.rot90(label, turns, (-2, -1))
        if torch.rand(()) < 0.5:
            image, label = image.flip(-1), label.flip(-1)
        return image, label

    @staticmethod
    def _jitter(image: torch.Tensor) -> torch.Tensor:
        radar, optical = image[: len(RADAR)], image[len(RADAR) :]
        radar = radar + torch.randn(len(RADAR), 1, 1) * 0.5
        gain = 1 + (torch.rand(()) - 0.5) * 0.4 + torch.randn(len(optical), 1, 1) * 0.05
        haze = torch.tensor(HAZE).view(-1, 1, 1) * (torch.rand(()) * 1.8 - 0.2)
        return torch.cat([radar, (optical * gain - haze).clamp(min=0)])
