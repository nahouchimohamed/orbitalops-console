"""Train one water segmentation model on Sen1Floods11."""

import argparse
import json
import time
from pathlib import Path

import numpy as np
import torch
from torch.nn import functional as F
from torch.utils.data import DataLoader

from vision.bands import IGNORE, MODALITIES, channel_indices
from vision.dataset import Chips, CropDataset, channel_stats, load_split, without_haze
from vision.metrics import confusion, iou
from vision.model import WaterNet

THRESHOLDS = np.round(np.arange(0.2, 0.81, 0.05), 2)


def segmentation_loss(logits: torch.Tensor, label: torch.Tensor) -> torch.Tensor:
    """Cross entropy plus soft Dice, skipping unlabelled pixels."""
    valid = (label != IGNORE).float()
    target = (label == 1).float()
    logits = logits.squeeze(1)
    entropy = F.binary_cross_entropy_with_logits(logits, target, reduction="none")
    entropy = (entropy * valid).sum() / valid.sum().clamp(min=1)
    probability = logits.sigmoid() * valid
    overlap = (probability * target).sum()
    dice = 1 - (2 * overlap + 1) / (probability.sum() + (target * valid).sum() + 1)
    return entropy + dice


@torch.inference_mode()
def predict(model: WaterNet, chips: Chips, modality: str, batch: int = 8) -> np.ndarray:
    """Water probability for every pixel of every chip."""
    model.eval()
    channels = channel_indices(modality)
    outputs = []
    for start in range(0, len(chips.names), batch):
        images = torch.from_numpy(chips.images[start : start + batch][:, channels])
        logits = model(images.contiguous(memory_format=torch.channels_last))
        outputs.append(logits.sigmoid().squeeze(1).numpy())
    return np.concatenate(outputs)


def join(first: Chips, second: Chips) -> Chips:
    return Chips(
        first.names + second.names,
        np.concatenate([first.images, second.images]),
        np.concatenate([first.labels, second.labels]),
    )


def chip_counts(masks: np.ndarray, chips: Chips) -> np.ndarray:
    return np.stack([confusion(m, y) for m, y in zip(masks, chips.labels, strict=True)])


def best_threshold(scores: np.ndarray, chips: Chips, thresholds=THRESHOLDS) -> tuple[float, float]:
    results = [float(iou(chip_counts(scores > t, chips).sum(axis=0))) for t in thresholds]
    best = int(np.argmax(results))
    return float(thresholds[best]), results[best]


def train(args: argparse.Namespace) -> None:
    torch.manual_seed(args.seed)
    torch.set_num_threads(args.threads)
    train_chips, valid_chips = load_split(args.data, "train"), load_split(args.data, "valid")
    # Select on both kinds of reflectance: one is used for scoring, the other in live use.
    valid_chips = join(valid_chips, without_haze(valid_chips))

    channels = channel_indices(args.modality)
    mean, std = channel_stats(train_chips)
    model = WaterNet(torch.from_numpy(mean[channels]), torch.from_numpy(std[channels]))
    model = model.to(memory_format=torch.channels_last)
    loader = DataLoader(
        CropDataset(train_chips, args.modality, args.crop),
        batch_size=args.batch,
        shuffle=True,
        drop_last=True,
    )
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    schedule = torch.optim.lr_scheduler.OneCycleLR(
        optimizer, args.lr, total_steps=args.epochs * len(loader), pct_start=0.2
    )

    args.out.mkdir(parents=True, exist_ok=True)
    best, history = 0.0, []
    for epoch in range(1, args.epochs + 1):
        started, losses = time.perf_counter(), []
        model.train()
        for images, labels in loader:
            loss = segmentation_loss(
                model(images.contiguous(memory_format=torch.channels_last)), labels
            )
            optimizer.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            schedule.step()
            losses.append(loss.item())

        row = {"epoch": epoch, "loss": round(float(np.mean(losses)), 4)}
        if epoch % args.validate_every == 0 or epoch == args.epochs:
            threshold, score = best_threshold(
                predict(model, valid_chips, args.modality), valid_chips
            )
            row |= {"valid_iou": round(score, 4), "threshold": threshold}
            if score > best:
                best = score
                torch.save(
                    {
                        "state": model.state_dict(),
                        "modality": args.modality,
                        "bands": MODALITIES[args.modality],
                        "threshold": threshold,
                        "valid_iou": score,
                        "epoch": epoch,
                        "seed": args.seed,
                    },
                    args.out / f"{args.modality}.pt",
                )
        row["seconds"] = round(time.perf_counter() - started, 1)
        history.append(row)
        print(json.dumps(row), flush=True)
    (args.out / f"{args.modality}_history.json").write_text(json.dumps(history, indent=1))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--modality", choices=sorted(MODALITIES), required=True)
    parser.add_argument("--data", type=Path, default=Path("data/sen1floods11"))
    parser.add_argument("--out", type=Path, default=Path("runs"))
    parser.add_argument("--epochs", type=int, default=40)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--crop", type=int, default=256)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--threads", type=int, default=torch.get_num_threads())
    parser.add_argument("--validate-every", type=int, default=2)
    train(parser.parse_args())
