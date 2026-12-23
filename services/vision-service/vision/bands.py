"""Band layout shared by training and live inference.

Every model takes physical units: decibels for radar, reflectance for optical.
Normalisation lives inside the network, so both paths feed it the same thing.
"""

RADAR = ("VV", "VH")
OPTICAL = ("B02", "B03", "B04", "B08", "B11", "B12")

# Position of each optical band in the 13-band Sen1Floods11 chips.
SEN1FLOODS11_OPTICAL_INDEX = (1, 2, 3, 7, 11, 12)
REFLECTANCE_SCALE = 10_000.0

MODALITIES: dict[str, tuple[str, ...]] = {
    "radar": RADAR,
    "optical": OPTICAL,
    "fusion": RADAR + OPTICAL,
}

IGNORE = 255


def channel_indices(modality: str) -> list[int]:
    """Positions of a modality's channels inside the full fusion stack."""
    stack = MODALITIES["fusion"]
    return [stack.index(name) for name in MODALITIES[modality]]
