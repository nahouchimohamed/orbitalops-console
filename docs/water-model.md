# Water segmentation model card

A U-Net with an ImageNet-pretrained MobileNetV2 encoder (2.7 M parameters) that marks water in Sentinel-2 images at 10 m. It reads six bands (B02, B03, B04, B08, B11, B12) as reflectance and returns a water probability per pixel.

## Data

[Sen1Floods11](https://github.com/cloudtostreet/Sen1Floods11), hand-labelled part: 446 chips of 512 × 512 pixels from 11 flood events, with matching Sentinel-1 and Sentinel-2 images. The official splits are used: 252 training, 89 validation and 90 test chips, plus 15 chips from Bolivia, a region absent from the other three.

## Training

Dice plus cross-entropy loss, AdamW, 40 epochs of 256 × 256 crops with flips, rotations and brightness changes.

The training images are top-of-atmosphere reflectance and still contain haze. The live service reads surface reflectance, where haze is removed and clear water can be ten times darker. A first version of the model scored just as well on the test split, yet missed half of the sea in one live image of Jakarta. Training now removes a random amount of haze per crop, and the model is selected and scored on both kinds of image.

## Results

IoU with 95% intervals:

| Method | Test | Test, haze removed | Bolivia | Bolivia, haze removed |
|---|---|---|---|---|
| **Optical network (deployed)** | 0.85 (0.79–0.89) | 0.84 (0.78–0.89) | 0.79 (0.67–0.86) | 0.80 (0.67–0.87) |
| Radar + optical network | 0.84 (0.77–0.89) | 0.83 (0.76–0.89) | 0.76 (0.62–0.85) | 0.75 (0.62–0.84) |
| Radar network | 0.64 (0.50–0.75) | 0.64 (0.50–0.75) | 0.65 (0.46–0.73) | 0.65 (0.46–0.73) |
| MNDWI threshold | 0.79 (0.70–0.85) | 0.80 (0.71–0.86) | 0.70 (0.51–0.81) | 0.57 (0.35–0.65) |
| NDWI threshold | 0.73 (0.60–0.82) | 0.67 (0.55–0.76) | 0.79 (0.67–0.87) | 0.44 (0.26–0.51) |
| Otsu on radar | 0.21 (0.14–0.28) | 0.21 (0.14–0.28) | 0.35 (0.15–0.54) | 0.35 (0.15–0.54) |

F1 of the deployed network, in the same column order: 0.92, 0.92, 0.88, 0.89.

Pixels are pooled per split and intervals come from 2,000 bootstrap draws of whole chips. The index thresholds were tuned on validation chips of the matching kind, while each network uses one threshold for both.

IoU gain of the deployed network over the strongest baseline of each column:

- **Test split:** +0.063 (+0.035 to +0.100), and +0.045 (+0.018 to +0.089) with haze removed.
- **Bolivia:** -0.004 (-0.044 to +0.033), which is a tie with NDWI on only 15 chips. With haze removed it is +0.231 (+0.174 to +0.343), because the index thresholds do not carry over to a new region.
- **Radar** alone is clearly weaker, and adding it to the optical bands gave no measurable gain.

"Haze removed" is a simulation with fixed amounts per band, and training uses the same recipe, so those columns favour the networks somewhat. Each network was trained once with one seed, so small gaps between networks should not be over-read.

The optical network is deployed because the live catalogue serves Sentinel-2 only.

### Live check without labels

On three dates over Jakarta port, the first version found 49%, 82% and 92% of a patch of open sea. The current one finds at least 99.9% on all three. These dates revealed the problem, so they show that it is fixed, not how accurate the model is elsewhere.

![The four test chips with the most wrong pixels](../services/vision-service/reports/failures.jpg)

Most remaining errors are thin cloud (Ghana), and shallow or muddy water with unclear edges (Pakistan, Paraguay).

## Limits

- There are no labels for live scenes, so accuracy there has only been checked by eye.
- Dark roofs, building shadows and wet roads can be marked as water, which appears as small "new water" patches in cities.
- Cloud shadows that the Sentinel-2 cloud mask misses are often marked as new water. Under broken cloud over Jakarta this added about 6 km² of false new water in a 554 km² area.
- Clouds hide floods. The service reports the clear share of each date and drops dates below 40%.
- A date is called unusual only relative to the other dates in the same analysis. It is not a flood warning.

## Reproduce

```bash
cd services/vision-service
pip install -e ".[train,dev]"
python -m vision.download                      # 1.7 GB
for m in optical radar fusion; do python -m vision.train --modality $m; done
python -m vision.evaluate                      # reports/metrics.json, reports/failures.jpg
python -m vision.export                        # models/water_optical.onnx
```

Training runs on a CPU: about one minute per epoch for 40 epochs with all three networks running side by side on six cores.

## Use your own model

Model files are not in this repository. The service loads `models/water_optical.onnx`, or the file named by `MODEL_PATH`, together with a `.json` file of the same name. Any ONNX model works if it has:

- an input `image` of shape `(1, 6, tile, tile)`: reflectance from 0 to 1 in the band order above
- an output `water` of shape `(1, tile, tile)`: water probability from 0 to 1

```json
{"version": "my-model-1", "bands": ["B02", "B03", "B04", "B08", "B11", "B12"], "tile": 512, "threshold": 0.5}
```
