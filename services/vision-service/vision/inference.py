"""Run the exported water model with ONNX Runtime."""

import json
from pathlib import Path

import numpy as np
import onnxruntime as ort

from vision.bands import OPTICAL
from vision.raster import predict_tiled

DEFAULT_MODEL = Path(__file__).parent / "weights" / "water_optical.onnx"


class WaterModel:
    def __init__(self, path: Path = DEFAULT_MODEL, threads: int = 0):
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        self.session = ort.InferenceSession(
            path, sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.info = json.loads(path.with_suffix(".json").read_text())
        if tuple(self.info["bands"]) != OPTICAL:
            raise ValueError(f"model expects bands {self.info['bands']}, service reads {OPTICAL}")
        self.threshold = float(self.info["threshold"])
        self.tile = int(self.info["tile"])

    def _predict(self, image: np.ndarray) -> np.ndarray:
        (output,) = self.session.run(["water"], {"image": image[None].astype(np.float32)})
        return output[0]

    def water_mask(self, image: np.ndarray) -> np.ndarray:
        return predict_tiled(image, self._predict, tile=self.tile) > self.threshold
