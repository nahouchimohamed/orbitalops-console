"""U-Net with an ImageNet-pretrained MobileNetV2 encoder."""

import torch
from torch import nn
from torch.nn import functional as F
from torchvision.models import MobileNet_V2_Weights, mobilenet_v2

# Encoder stages at strides 2, 4, 8, 16 and 32: (last layer index, output channels).
STAGES = ((1, 16), (3, 24), (6, 32), (13, 96), (17, 320))
DECODER_WIDTHS = (128, 64, 48, 32)


class DecoderBlock(nn.Module):
    def __init__(self, inputs: int, skip: int, outputs: int):
        super().__init__()
        self.layers = nn.Sequential(
            nn.Conv2d(inputs + skip, outputs, 3, padding=1, bias=False),
            nn.BatchNorm2d(outputs),
            nn.ReLU(inplace=True),
            nn.Conv2d(outputs, outputs, 3, padding=1, bias=False),
            nn.BatchNorm2d(outputs),
            nn.ReLU(inplace=True),
        )

    def forward(self, x: torch.Tensor, skip: torch.Tensor) -> torch.Tensor:
        x = F.interpolate(x, scale_factor=2.0, mode="nearest")
        return self.layers(torch.cat([x, skip], dim=1))


class WaterNet(nn.Module):
    """Map an image in physical units to one water logit per pixel."""

    def __init__(self, mean: torch.Tensor, std: torch.Tensor, pretrained: bool = True):
        super().__init__()
        self.register_buffer("mean", mean.view(1, -1, 1, 1))
        self.register_buffer("std", std.view(1, -1, 1, 1))

        weights = MobileNet_V2_Weights.IMAGENET1K_V2 if pretrained else None
        features = mobilenet_v2(weights=weights).features
        features[0][0] = adapt_first_layer(features[0][0], len(mean))

        starts = [0] + [last + 1 for last, _ in STAGES[:-1]]
        self.encoder = nn.ModuleList(
            features[start : last + 1] for start, (last, _) in zip(starts, STAGES, strict=True)
        )
        channels = [width for _, width in STAGES]
        self.decoder = nn.ModuleList()
        current = channels[-1]
        for skip, width in zip(reversed(channels[:-1]), DECODER_WIDTHS, strict=True):
            self.decoder.append(DecoderBlock(current, skip, width))
            current = width
        self.head = nn.Conv2d(current, 1, 1)

    def forward(self, image: torch.Tensor) -> torch.Tensor:
        x = (image - self.mean) / self.std
        skips = []
        for stage in self.encoder:
            x = stage(x)
            skips.append(x)
        for block, skip in zip(self.decoder, reversed(skips[:-1]), strict=True):
            x = block(x, skip)
        logits = self.head(x)
        return F.interpolate(logits, scale_factor=2.0, mode="bilinear", align_corners=False)


def adapt_first_layer(conv: nn.Conv2d, channels: int) -> nn.Conv2d:
    """Reuse RGB filters for any number of bands, keeping the activation scale."""
    adapted = nn.Conv2d(
        channels, conv.out_channels, conv.kernel_size, conv.stride, conv.padding, bias=False
    )
    with torch.no_grad():
        average = conv.weight.mean(dim=1, keepdim=True)
        adapted.weight.copy_(average.repeat(1, channels, 1, 1) * 3 / channels)
    return adapted
