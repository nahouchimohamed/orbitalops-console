"""Export a checkpoint to ONNX and prove it matches PyTorch."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import onnxruntime as ort
import torch
from torch import nn

from vision.model import WaterNet


class Probability(nn.Module):
    def __init__(self, model: WaterNet):
        super().__init__()
        self.model = model

    def forward(self, image: torch.Tensor) -> torch.Tensor:
        return self.model(image).sigmoid().squeeze(1)


def load_checkpoint(path: Path) -> tuple[WaterNet, dict]:
    checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    channels = len(checkpoint["bands"])
    model = WaterNet(torch.zeros(channels), torch.ones(channels), pretrained=False)
    model.load_state_dict(checkpoint.pop("state"))
    return model.eval(), checkpoint


def export(checkpoint: Path, target: Path, tile: int = 512, tolerance: float = 1e-3) -> float:
    """Write the model and return the largest probability difference from PyTorch."""
    model, info = load_checkpoint(checkpoint)
    wrapped = Probability(model).eval()
    example = torch.rand(1, len(info["bands"]), tile, tile) * 0.4
    target.parent.mkdir(parents=True, exist_ok=True)
    torch.onnx.export(
        wrapped,
        (example,),
        target,
        input_names=["image"],
        output_names=["water"],
        dynamo=True,
        external_data=False,
    )

    session = ort.InferenceSession(target, providers=["CPUExecutionProvider"])
    (exported,) = session.run(["water"], {"image": example.numpy()})
    with torch.inference_mode():
        difference = float(np.abs(wrapped(example).numpy() - exported).max())
    if difference > tolerance:
        raise RuntimeError(f"ONNX output differs from PyTorch by {difference:.5f}")

    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    summary = {
        "version": f"{info['modality']}-{digest[:12]}",
        "modality": info["modality"],
        "bands": list(info["bands"]),
        "tile": tile,
        "threshold": info["threshold"],
        "valid_iou": round(info["valid_iou"], 4),
        "epoch": info["epoch"],
    }
    target.with_suffix(".json").write_text(json.dumps(summary, indent=2) + "\n")
    return difference


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, default=Path("runs/optical.pt"))
    parser.add_argument("--out", type=Path, default=Path("vision/weights/water_optical.onnx"))
    args = parser.parse_args()
    print(f"largest difference from PyTorch: {export(args.checkpoint, args.out):.2e}")
