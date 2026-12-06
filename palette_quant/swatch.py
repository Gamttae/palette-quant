"""Render a palette as a PNG swatch sheet, or export it as .gpl / .hex."""

from __future__ import annotations

import os
from typing import Sequence, Tuple

from .errors import PaletteQuantError
from .palettes import RGB, to_gpl, to_hex_text, validate_palette
from .png import encode_rgba, write_png

BACKGROUND = (24, 24, 28, 255)


def swatch_rgba(
    colors: Sequence[RGB],
    columns: int = 8,
    cell: int = 24,
    gap: int = 2,
) -> Tuple[int, int, bytes]:
    """Build a grid of colour cells. Returns ``(width, height, rgba)``."""
    colors = validate_palette(colors)
    if columns < 1:
        raise PaletteQuantError("--swatch-columns must be at least 1")
    if cell < 1:
        raise PaletteQuantError("--swatch-cell must be at least 1")
    if gap < 0:
        raise PaletteQuantError("gap cannot be negative")
    columns = min(columns, len(colors))
    rows = (len(colors) + columns - 1) // columns
    width = columns * cell + (columns + 1) * gap
    height = rows * cell + (rows + 1) * gap
    pixels = bytearray(bytes(BACKGROUND) * (width * height))
    for index, color in enumerate(colors):
        column = index % columns
        row = index // columns
        x0 = gap + column * (cell + gap)
        y0 = gap + row * (cell + gap)
        pixel = bytes((color[0], color[1], color[2], 255))
        for y in range(y0, y0 + cell):
            start = (y * width + x0) * 4
            pixels[start : start + cell * 4] = pixel * cell
    return width, height, bytes(pixels)


def write_swatch(
    path: str,
    colors: Sequence[RGB],
    columns: int = 8,
    cell: int = 24,
) -> None:
    extension = os.path.splitext(path)[1].lower()
    if extension == ".png":
        width, height, pixels = swatch_rgba(colors, columns=columns, cell=cell)
        write_png(path, encode_rgba(width, height, pixels))
        return
    if extension in (".gpl", ".hex", ".txt"):
        text = to_gpl(colors) if extension == ".gpl" else to_hex_text(colors)
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text)
        except OSError as exc:
            raise PaletteQuantError("could not write %s: %s" % (path, exc)) from None
        return
    raise PaletteQuantError("--swatch-out must end in .png, .gpl, .hex or .txt (got %r)" % path)
