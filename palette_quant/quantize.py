"""Palette quantization, ordered/error-diffusion dithering and median-cut palettes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from .errors import PaletteQuantError
from .palettes import MAX_COLORS, RGB, validate_palette
from .png import PNGImage

BAYER4 = (
    (0, 8, 2, 10),
    (12, 4, 14, 6),
    (3, 11, 1, 9),
    (15, 7, 13, 5),
)
BAYER8 = (
    (0, 32, 8, 40, 2, 34, 10, 42),
    (48, 16, 56, 24, 50, 18, 58, 26),
    (12, 44, 4, 36, 14, 46, 6, 38),
    (60, 28, 52, 20, 62, 30, 54, 22),
    (3, 35, 11, 43, 1, 33, 9, 41),
    (51, 19, 59, 27, 49, 17, 57, 25),
    (15, 47, 7, 39, 13, 45, 5, 37),
    (63, 31, 55, 23, 61, 29, 53, 21),
)
DITHER_MODES = ("none", "bayer4", "bayer8", "floyd")
METRICS = ("rgb", "weighted")


def clamp_byte(value: float) -> int:
    if value <= 0:
        return 0
    if value >= 255:
        return 255
    return int(value + 0.5)


def metric_weights(metric: str) -> Tuple[int, int, int]:
    if metric == "rgb":
        return (1, 1, 1)
    if metric == "weighted":
        # Rough perceptual weighting (red 2, green 4, blue 3), a common low-cost choice
        # for palette matching without a colour-space round trip.
        return (2, 4, 3)
    raise PaletteQuantError("unknown colour metric %r" % metric)


def nearest_index(
    color: Sequence[int],
    palette: Sequence[RGB],
    weights: Tuple[int, int, int] = (1, 1, 1),
    cache: Optional[Dict[Tuple[int, int, int], int]] = None,
) -> int:
    """Index of the closest palette colour (squared distance, no gamma correction)."""
    key = (int(color[0]), int(color[1]), int(color[2]))
    if cache is not None:
        found = cache.get(key)
        if found is not None:
            return found
    red, green, blue = key
    wr, wg, wb = weights
    best_index = 0
    best_distance = None
    for index, entry in enumerate(palette):
        dr = red - entry[0]
        dg = green - entry[1]
        db = blue - entry[2]
        distance = wr * dr * dr + wg * dg * dg + wb * db * db
        if best_distance is None or distance < best_distance:
            best_distance = distance
            best_index = index
            if distance == 0:
                break
    if cache is not None:
        cache[key] = best_index
    return best_index


def collect_colors(
    rgba: bytes, alpha_threshold: int = 128, max_samples: int = 300_000
) -> Dict[RGB, int]:
    """Count opaque colours, sampling large images so palette building stays fast."""
    pixel_count = len(rgba) // 4
    if pixel_count == 0:
        raise PaletteQuantError("the image has no pixels")
    step = max(1, pixel_count // max_samples)
    counts: Dict[RGB, int] = {}
    for index in range(0, pixel_count, step):
        offset = index * 4
        if rgba[offset + 3] < alpha_threshold:
            continue
        key = (rgba[offset], rgba[offset + 1], rgba[offset + 2])
        counts[key] = counts.get(key, 0) + 1
    if not counts:
        raise PaletteQuantError("no opaque pixels to build a palette from; lower --alpha-threshold")
    return counts


class _Box:
    def __init__(self, colors: List[Tuple[RGB, int]]) -> None:
        self.colors = colors
        self.total = sum(count for _, count in colors)
        self.ranges = [
            max(color[channel] for color, _ in colors) - min(color[channel] for color, _ in colors)
            for channel in range(3)
        ]
        self.widest = max(range(3), key=lambda channel: self.ranges[channel])

    @property
    def splittable(self) -> bool:
        return len(self.colors) > 1 and self.ranges[self.widest] > 0

    def average(self) -> RGB:
        if self.total == 0:
            color = self.colors[0][0]
            return (color[0], color[1], color[2])
        sums = [0, 0, 0]
        for color, count in self.colors:
            sums[0] += color[0] * count
            sums[1] += color[1] * count
            sums[2] += color[2] * count
        return (
            clamp_byte(sums[0] / self.total),
            clamp_byte(sums[1] / self.total),
            clamp_byte(sums[2] / self.total),
        )

    def split(self) -> Tuple[_Box, _Box]:
        channel = self.widest
        ordered = sorted(self.colors, key=lambda item: (item[0][channel], item[0]))
        half = self.total / 2.0
        running = 0
        split_at = 0
        for index, (_, count) in enumerate(ordered):
            running += count
            if running >= half:
                split_at = index + 1
                break
        split_at = min(max(split_at, 1), len(ordered) - 1)
        return _Box(ordered[:split_at]), _Box(ordered[split_at:])


def median_cut(colors: Mapping[RGB, int], count: int) -> List[RGB]:
    """Median-cut quantization to at most ``count`` colours, most common first."""
    if count < 1:
        raise PaletteQuantError("--colors must be at least 1")
    if count > MAX_COLORS:
        raise PaletteQuantError("--colors cannot exceed %d" % MAX_COLORS)
    if not colors:
        raise PaletteQuantError("no colours to quantize")

    boxes = [_Box(list(colors.items()))]
    while len(boxes) < count:
        candidates = [box for box in boxes if box.splittable]
        if not candidates:
            break
        box = max(candidates, key=lambda item: (item.ranges[item.widest], item.total))
        left, right = box.split()
        boxes.remove(box)
        boxes.extend([left, right])

    palettes: List[Tuple[RGB, int]] = [(box.average(), box.total) for box in boxes]
    palettes.sort(key=lambda item: (-item[1], item[0]))
    return [color for color, _ in palettes]


def palette_from_image(image: PNGImage, count: int, alpha_threshold: int = 128) -> List[RGB]:
    """Build an N-colour palette from the image with median cut."""
    counts = collect_colors(image.rgba, alpha_threshold)
    return validate_palette(median_cut(counts, count), max_colors=MAX_COLORS)


@dataclass
class QuantizeResult:
    rgba: bytes
    palette: List[RGB]
    indices: Optional[bytes] = None
    output_palette: Optional[List[Tuple[int, int, int, int]]] = None
    transparent_index: Optional[int] = None
    transparent_pixels: int = 0
    opaque_pixels: int = 0
    exact_pixels: int = 0


def _floyd(
    image: PNGImage,
    palette: Sequence[RGB],
    weights: Tuple[int, int, int],
    strength: float,
    serpentine: bool,
    transparent: bytearray,
    out: bytearray,
    indices: Optional[bytearray],
    cache: Dict[Tuple[int, int, int], int],
) -> int:
    width, height = image.width, image.height
    source = image.rgba
    # Floating-point error carried into each pixel of the current and next row.
    current = [0.0] * (width * 3)
    following = [0.0] * (width * 3)
    factor = strength / 32.0
    exact = 0

    for y in range(height):
        order = range(width)
        direction = 1
        if serpentine and y % 2 == 1:
            order = range(width - 1, -1, -1)
            direction = -1

        for x in order:
            index = y * width + x
            if transparent[index]:
                continue
            offset = index * 4
            base = x * 3
            red = clamp_byte(source[offset] + current[base])
            green = clamp_byte(source[offset + 1] + current[base + 1])
            blue = clamp_byte(source[offset + 2] + current[base + 2])
            chosen = nearest_index((red, green, blue), palette, weights, cache)
            target = palette[chosen]
            if (red, green, blue) == target:
                exact += 1
            out[offset : offset + 4] = bytes((target[0], target[1], target[2], source[offset + 3]))
            if indices is not None:
                indices[index] = chosen
            errors = (
                (red - target[0]) * factor,
                (green - target[1]) * factor,
                (blue - target[2]) * factor,
            )
            neighbours = (
                (x + direction, current, 7.0 / 16.0),
                (x - direction, following, 3.0 / 16.0),
                (x, following, 5.0 / 16.0),
                (x + direction, following, 1.0 / 16.0),
            )
            for nx, buffer, weight in neighbours:
                if 0 <= nx < width:
                    for channel in range(3):
                        buffer[nx * 3 + channel] += errors[channel] * weight
        current, following = following, current
        for index in range(len(following)):
            following[index] = 0.0
    return exact


def quantize(
    image: PNGImage,
    palette: Sequence[RGB],
    dither: str = "none",
    strength: int = 32,
    alpha_threshold: int = 128,
    metric: str = "rgb",
    serpentine: bool = True,
    mode: str = "rgba",
) -> QuantizeResult:
    """Map every pixel onto ``palette`` and return RGBA (and optionally index) data."""
    if dither not in DITHER_MODES:
        raise PaletteQuantError(
            "unknown dither mode %r; choose one of %s" % (dither, ", ".join(DITHER_MODES))
        )
    if mode not in ("rgba", "indexed"):
        raise PaletteQuantError("output mode must be rgba or indexed")
    if not 0 <= strength <= 255:
        raise PaletteQuantError("--dither-strength must be between 0 and 255")
    if not 0 <= alpha_threshold <= 255:
        raise PaletteQuantError("--alpha-threshold must be between 0 and 255")
    weights = metric_weights(metric)
    palette = validate_palette(palette, max_colors=MAX_COLORS)

    width, height = image.width, image.height
    source = image.rgba
    transparent = bytearray(width * height)
    transparent_count = 0
    for index in range(width * height):
        if source[index * 4 + 3] < alpha_threshold:
            transparent[index] = 1
            transparent_count += 1

    transparent_index: Optional[int] = None
    output_palette: Optional[List[Tuple[int, int, int, int]]] = None
    if mode == "indexed":
        if transparent_count and len(palette) >= MAX_COLORS:
            raise PaletteQuantError(
                "the palette already uses all %d index slots, so transparency cannot be "
                "stored in an indexed PNG; use --format rgba" % MAX_COLORS
            )
        output_palette = [(r, g, b, 255) for r, g, b in palette]
        if transparent_count:
            transparent_index = len(output_palette)
            output_palette.append((0, 0, 0, 0))

    out = bytearray(width * height * 4)
    indices = bytearray(width * height) if mode == "indexed" else None
    for index in range(width * height):
        if transparent[index]:
            if indices is not None and transparent_index is not None:
                indices[index] = transparent_index

    cache: Dict[Tuple[int, int, int], int] = {}
    exact = 0
    if dither == "floyd":
        exact = _floyd(
            image,
            palette,
            weights,
            strength,
            serpentine,
            transparent,
            out,
            indices,
            cache,
        )
    else:
        matrix = BAYER4 if dither == "bayer4" else BAYER8
        size = len(matrix)
        amplitude = strength
        for y in range(height):
            for x in range(width):
                index = y * width + x
                if transparent[index]:
                    continue
                offset = index * 4
                red, green, blue = source[offset], source[offset + 1], source[offset + 2]
                if dither != "none" and amplitude:
                    level = (matrix[y % size][x % size] + 0.5) / (size * size) - 0.5
                    shift = level * amplitude
                    red = clamp_byte(red + shift)
                    green = clamp_byte(green + shift)
                    blue = clamp_byte(blue + shift)
                chosen = nearest_index((red, green, blue), palette, weights, cache)
                target = palette[chosen]
                if (red, green, blue) == target:
                    exact += 1
                out[offset : offset + 4] = bytes(
                    (target[0], target[1], target[2], source[offset + 3])
                )
                if indices is not None:
                    indices[index] = chosen

    return QuantizeResult(
        rgba=bytes(out),
        palette=list(palette),
        indices=bytes(indices) if indices is not None else None,
        output_palette=output_palette,
        transparent_index=transparent_index,
        transparent_pixels=transparent_count,
        opaque_pixels=width * height - transparent_count,
        exact_pixels=exact,
    )
