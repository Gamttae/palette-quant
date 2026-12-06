"""Image and palette-fit analysis used by ``palette-quant inspect``."""

from __future__ import annotations

import math
from collections import Counter
from typing import Dict, List, Optional, Sequence, Tuple

from .errors import PaletteQuantError
from .palettes import RGB, validate_palette
from .png import PNGImage
from .quantize import nearest_index


def format_bytes(size: int) -> str:
    if size < 1024:
        return "%d B" % size
    if size < 1024 * 1024:
        return "%.1f KB" % (size / 1024.0)
    return "%.1f MB" % (size / (1024.0 * 1024.0))


def hex_color(color: Sequence[int]) -> str:
    return "#%02x%02x%02x" % (color[0], color[1], color[2])


def analyze_image(
    image: PNGImage,
    palette: Optional[Sequence[RGB]] = None,
    alpha_threshold: int = 128,
    top: int = 8,
) -> Dict[str, object]:
    if not 0 <= alpha_threshold <= 255:
        raise PaletteQuantError("--alpha-threshold must be between 0 and 255")
    counts: Counter = Counter()
    unique_rgba = set()
    transparent = 0
    for index in range(image.width * image.height):
        offset = index * 4
        red, green, blue, alpha = image.rgba[offset : offset + 4]
        if alpha < alpha_threshold:
            transparent += 1
            continue
        unique_rgba.add((red, green, blue, alpha))
        counts[(red, green, blue)] += 1

    opaque = image.width * image.height - transparent
    report: Dict[str, object] = {
        "width": image.width,
        "height": image.height,
        "format": "%d-bit %s%s"
        % (
            image.source_bit_depth,
            image.color_type_name,
            ", interlaced" if image.interlaced else "",
        ),
        "file_size": image.file_size,
        "palette_colors_in_file": len(image.palette) if image.palette else 0,
        "unique_colors": len(counts),
        "unique_rgba": len(unique_rgba),
        "transparent_pixels": transparent,
        "opaque_pixels": opaque,
        "top_colors": [],
    }
    top_colors = []
    for color, count in counts.most_common(max(0, top)):
        top_colors.append(
            {
                "hex": hex_color(color),
                "count": count,
                "share": count / opaque if opaque else 0.0,
            }
        )
    report["top_colors"] = top_colors

    if palette is not None:
        palette = validate_palette(palette)
        palette_set = set(palette)
        usage = [0] * len(palette)
        exact_usage = [0] * len(palette)
        cache: Dict[Tuple[int, int, int], int] = {}
        exact_pixels = 0
        outside_colors = 0
        total_distance = 0.0
        max_distance = 0.0
        worst = None
        for color, count in counts.items():
            index = nearest_index(color, palette, cache=cache)
            usage[index] += count
            distance = math.sqrt(
                (color[0] - palette[index][0]) ** 2
                + (color[1] - palette[index][1]) ** 2
                + (color[2] - palette[index][2]) ** 2
            )
            total_distance += distance * count
            if distance > max_distance:
                max_distance = distance
                worst = color
            if color in palette_set:
                exact_pixels += count
                exact_usage[index] += count
            else:
                outside_colors += 1
        usage_rows = []
        for index, count in enumerate(usage):
            if count == 0:
                continue
            usage_rows.append(
                {
                    "index": index,
                    "hex": hex_color(palette[index]),
                    "count": count,
                    "share": count / opaque if opaque else 0.0,
                    "exact_pixels": exact_usage[index],
                }
            )
        usage_rows.sort(key=lambda row: (-int(row["count"]), int(row["index"])))
        report["palette"] = {
            "colors": len(palette),
            "exact_pixels": exact_pixels,
            "exact_share": exact_pixels / opaque if opaque else 0.0,
            "outside_colors": outside_colors,
            "mean_distance": total_distance / opaque if opaque else 0.0,
            "max_distance": max_distance,
            "worst_color": hex_color(worst) if worst else None,
            "used_colors": sum(1 for count in usage if count > 0),
            "usage": usage_rows,
        }
    return report


def render_analysis(report: Dict[str, object], top: int = 8) -> str:
    lines: List[str] = []
    lines.append("%dx%d %s" % (report["width"], report["height"], report["format"]))
    lines.append(
        "  file        %s (%d bytes)"
        % (format_bytes(int(report["file_size"])), report["file_size"])
    )
    lines.append(
        "  colours     %d unique RGB, %d unique RGBA"
        % (report["unique_colors"], report["unique_rgba"])
    )
    total = int(report["opaque_pixels"]) + int(report["transparent_pixels"])
    if report["transparent_pixels"]:
        lines.append(
            "  alpha       %d transparent of %d px (%.1f%%), threshold applied"
            % (
                report["transparent_pixels"],
                total,
                int(report["transparent_pixels"]) / total * 100.0,
            )
        )
    else:
        lines.append("  alpha       fully opaque")

    palette = report.get("palette")
    if isinstance(palette, dict):
        lines.append("")
        lines.append("palette fit (%d colours)" % palette["colors"])
        lines.append(
            "  exact       %d px (%.1f%%) are exactly a palette colour"
            % (palette["exact_pixels"], float(palette["exact_share"]) * 100.0)
        )
        lines.append("  outside     %d unique colours need mapping" % palette["outside_colors"])
        worst = palette["worst_color"]
        lines.append(
            "  distance    mean %.1f, max %.1f (RGB euclidean)%s"
            % (
                palette["mean_distance"],
                palette["max_distance"],
                " worst %s" % worst if worst else "",
            )
        )
        lines.append("  used        %d of %d colours" % (palette["used_colors"], palette["colors"]))
        usage = palette["usage"][: max(0, top)]
        if usage:
            lines.append("")
            lines.append("palette usage")
            for row in usage:
                lines.append(
                    "  %d  %s  %d px  %.1f%%"
                    % (row["index"], row["hex"], row["count"], float(row["share"]) * 100.0)
                )

    colors = report.get("top_colors") or []
    if colors:
        lines.append("")
        lines.append("top colours")
        for row in colors:
            lines.append(
                "  %s  %d px  %.1f%%" % (row["hex"], row["count"], float(row["share"]) * 100.0)
            )
    return "\n".join(lines)
