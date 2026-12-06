"""Built-in retro palettes and palette file parsing (.gpl, .hex, inline hex)."""

from __future__ import annotations

import os
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .errors import PaletteError

RGB = Tuple[int, int, int]
MAX_COLORS = 256


def _hex_colors(text: str) -> List[RGB]:
    compact = "".join(text.split()).lstrip("#")
    if len(compact) % 6 != 0:
        raise PaletteError("preset palette string is not a list of RRGGBB colours")
    return [
        (
            int(compact[i : i + 2], 16),
            int(compact[i + 2 : i + 4], 16),
            int(compact[i + 4 : i + 6], 16),
        )
        for i in range(0, len(compact), 6)
    ]


PRESETS: Dict[str, List[RGB]] = {
    "pico8": _hex_colors(
        "000000 1d2b53 7e2553 008751 ab5236 5f574f c2c3c7 fff1e8 "
        "ff004d ffa300 ffec27 00e436 29adff 83769c ff77a8 ffccaa"
    ),
    "gameboy": _hex_colors("0f380f 306230 8bac0f 9bbc0f"),
    "sweetie16": _hex_colors(
        "1a1c2c 5d275d b13e53 ef7d57 ffcd75 a7f070 38b764 257179 "
        "29366f 3b5dc9 41a6f6 73eff7 f4f4f4 94b0c2 566c86 333c57"
    ),
    "dawnbringer16": _hex_colors(
        "140c1c 442434 30346d 4e4a4e 854c30 346524 d04648 757161 "
        "597dce d27d2c 8595a1 6daa2c d2aa99 6dc2ca dad45e deeed6"
    ),
    "endesga32": _hex_colors(
        "be4a2f d77643 ead4aa e4a672 b86f50 733e39 3e2731 a22633 "
        "e43b44 f77622 feae34 fee761 63c74d 3e8948 265c42 193c3e "
        "124e89 0099db 2ce8f5 ffffff c0cbdc 8b9bb4 5a6988 3a4466 "
        "262b44 181425 ff0044 68386c b55088 f6757a e8b796 c28569"
    ),
    "cga16": _hex_colors(
        "000000 0000aa 00aa00 00aaaa aa0000 aa00aa aa5500 aaaaaa "
        "555555 5555ff 55ff55 55ffff ff5555 ff55ff ffff55 ffffff"
    ),
}

PRESET_ALIASES = {
    "pico-8": "pico8",
    "pico 8": "pico8",
    "gb": "gameboy",
    "dmg": "gameboy",
    "sweetie": "sweetie16",
    "db16": "dawnbringer16",
    "dawnbringer": "dawnbringer16",
    "endesga": "endesga32",
    "endesga-32": "endesga32",
    "cga": "cga16",
}


def preset_names() -> List[str]:
    return sorted(PRESETS)


def get_preset(name: str) -> List[RGB]:
    key = name.strip().lower()
    key = PRESET_ALIASES.get(key, key)
    if key not in PRESETS:
        raise PaletteError(
            "unknown palette %r; built-in palettes are: %s" % (name, ", ".join(preset_names()))
        )
    return list(PRESETS[key])


def parse_hex_line(line: str) -> Optional[RGB]:
    text = line.strip()
    if not text:
        return None
    if text.startswith(";"):
        return None
    token = text[1:] if text.startswith("#") else text
    if len(token) == 3:
        token = "".join(char * 2 for char in token)
    if len(token) != 6:
        raise PaletteError("expected #RRGGBB, got %r" % line.strip())
    try:
        return (int(token[0:2], 16), int(token[2:4], 16), int(token[4:6], 16))
    except ValueError:
        raise PaletteError("expected #RRGGBB, got %r" % line.strip()) from None


def _strip_comment(line: str) -> str:
    for marker in (";", "//"):
        position = line.find(marker)
        if position >= 0:
            line = line[:position]
    return line


def parse_hex(text: str) -> List[RGB]:
    """Parse hex colours: one per line, or comma/space separated, # or bare."""
    colors: List[RGB] = []
    for raw_line in text.splitlines():
        line = _strip_comment(raw_line).strip()
        if not line:
            continue
        parts = [part for part in line.replace(",", " ").split() if part]
        for part in parts:
            color = parse_hex_line(part)
            if color is not None:
                colors.append(color)
    if not colors:
        raise PaletteError("no colours found in the hex palette")
    return colors


def parse_gpl(text: str) -> List[RGB]:
    """Parse a GIMP/Aseprite .gpl palette."""
    colors: List[RGB] = []
    for number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        lowered = line.lower()
        if lowered.startswith("gimp palette") or lowered.startswith("name:"):
            continue
        if lowered.startswith("columns:") or lowered.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 3:
            raise PaletteError(".gpl line %d is not 'R G B': %r" % (number, raw_line))
        try:
            values = [int(parts[0]), int(parts[1]), int(parts[2])]
        except ValueError:
            raise PaletteError(".gpl line %d is not 'R G B': %r" % (number, raw_line)) from None
        if any(value < 0 or value > 255 for value in values):
            raise PaletteError(".gpl line %d is outside 0-255: %r" % (number, raw_line))
        colors.append((values[0], values[1], values[2]))
    if not colors:
        raise PaletteError("no colours found in the .gpl palette")
    return colors


def load_palette_file(path: str) -> List[RGB]:
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except OSError as exc:
        raise PaletteError("could not read palette %s: %s" % (path, exc)) from None
    if not text.strip():
        raise PaletteError("palette file %s is empty" % path)
    extension = os.path.splitext(path)[1].lower()
    if extension == ".gpl":
        return parse_gpl(text)
    if extension in (".hex", ".txt"):
        return parse_hex(text)
    if text.lstrip().lower().startswith("gimp palette"):
        return parse_gpl(text)
    return parse_hex(text)


def looks_like_hex_list(text: str) -> bool:
    return "#" in text or any(char.isdigit() for char in text)


def validate_palette(colors: Iterable[Sequence[int]], max_colors: int = MAX_COLORS) -> List[RGB]:
    cleaned: List[RGB] = []
    seen = set()
    for entry in colors:
        if len(entry) != 3:
            raise PaletteError("palette colours must be (r, g, b) triples")
        color = (int(entry[0]), int(entry[1]), int(entry[2]))
        if any(value < 0 or value > 255 for value in color):
            raise PaletteError("palette values must be between 0 and 255")
        if color in seen:
            continue
        seen.add(color)
        cleaned.append(color)
    if not cleaned:
        raise PaletteError("the palette is empty")
    if len(cleaned) > max_colors:
        raise PaletteError(
            "the palette holds %d colours, more than the %d an 8-bit image can index"
            % (len(cleaned), max_colors)
        )
    return cleaned


def resolve_palette(spec: Optional[str] = None, path: Optional[str] = None) -> List[RGB]:
    """Resolve --palette / --palette-file into a validated colour list."""
    if path is not None:
        return validate_palette(load_palette_file(path))
    if spec is None:
        raise PaletteError(
            "no palette given; use --palette NAME, --palette-file PATH or --colors N"
        )
    text = spec.strip()
    if not text:
        raise PaletteError("--palette is empty")
    key = PRESET_ALIASES.get(text.lower(), text.lower())
    if key in PRESETS:
        return validate_palette(PRESETS[key])
    if os.path.exists(text):
        return validate_palette(load_palette_file(text))
    if "#" in text or "," in text:
        return validate_palette(parse_hex(text))
    raise PaletteError(
        "unknown palette %r; built-in palettes are: %s (or pass hex colours like #ff004d,#00e436)"
        % (spec, ", ".join(preset_names()))
    )


def to_hex_text(colors: Sequence[Sequence[int]]) -> str:
    return "\n".join("#%02x%02x%02x" % (color[0], color[1], color[2]) for color in colors) + "\n"


def to_gpl(colors: Sequence[Sequence[int]], name: str = "palette-quant") -> str:
    lines = ["GIMP Palette", "Name: %s" % name, "Columns: 8", "#"]
    for index, color in enumerate(colors):
        lines.append("%3d %3d %3d\tcolor-%02d" % (color[0], color[1], color[2], index))
    return "\n".join(lines) + "\n"
