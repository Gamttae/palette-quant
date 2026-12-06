"""A small, dependency-free PNG decoder and encoder.

Reads every standard colour type (grayscale, RGB, indexed, grayscale+alpha, RGBA),
bit depth 1-16, with or without Adam7 interlacing. Everything is normalised to 8-bit
RGBA in memory. Writes 8-bit RGBA and 8-bit indexed PNGs (with a tRNS chunk when the
palette carries alpha).  Every chunk's CRC32 is checked while reading, so a damaged
file fails loudly instead of decoding to wrong pixels.
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence, Tuple

from .errors import PNGError

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
COLOR_TYPE_NAMES = {
    0: "grayscale",
    2: "rgb",
    3: "indexed",
    4: "grayscale+alpha",
    6: "rgba",
}
VALID_DEPTHS = {
    0: (1, 2, 4, 8, 16),
    2: (8, 16),
    3: (1, 2, 4, 8),
    4: (8, 16),
    6: (8, 16),
}
ADAM7 = (
    (0, 0, 8, 8),
    (4, 0, 8, 8),
    (0, 4, 4, 8),
    (2, 0, 4, 4),
    (0, 2, 2, 4),
    (1, 0, 2, 2),
    (0, 1, 1, 2),
)
MAX_PIXELS = 80_000_000

RGBA = Tuple[int, int, int, int]
RGB = Tuple[int, int, int]


@dataclass
class PNGImage:
    """A decoded image: always 8-bit RGBA, row-major."""

    width: int
    height: int
    rgba: bytes
    source_bit_depth: int = 8
    source_color_type: int = 6
    interlaced: bool = False
    palette: Optional[List[RGBA]] = None
    gamma: Optional[float] = None
    file_size: int = 0
    chunk_types: Tuple[str, ...] = ()

    @property
    def pixel_count(self) -> int:
        return self.width * self.height

    @property
    def color_type_name(self) -> str:
        return COLOR_TYPE_NAMES.get(self.source_color_type, "unknown")

    def pixel(self, x: int, y: int) -> RGBA:
        offset = (y * self.width + x) * 4
        return tuple(self.rgba[offset : offset + 4])  # type: ignore[return-value]

    def rows(self) -> List[bytes]:
        stride = self.width * 4
        return [self.rgba[y * stride : (y + 1) * stride] for y in range(self.height)]


def _read_chunks(data: bytes, verify_crc: bool = True) -> List[Tuple[bytes, bytes]]:
    if len(data) < 8:
        raise PNGError("file is too short to be a PNG")
    if not data.startswith(PNG_SIGNATURE):
        raise PNGError("not a PNG file (missing signature)")
    chunks: List[Tuple[bytes, bytes]] = []
    pos = 8
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        ctype = data[pos + 4 : pos + 8]
        start = pos + 8
        end = start + length
        if end + 4 > len(data):
            raise PNGError("truncated PNG chunk %r" % ctype.decode("latin-1"))
        payload = data[start:end]
        if verify_crc:
            stored = struct.unpack(">I", data[end : end + 4])[0]
            computed = zlib.crc32(ctype + payload) & 0xFFFFFFFF
            if stored != computed:
                raise PNGError(
                    "CRC32 mismatch in %r chunk: stored 0x%08x, computed 0x%08x; the file is "
                    "damaged (pass --ignore-crc to decode it anyway)"
                    % (ctype.decode("latin-1"), stored, computed)
                )
        chunks.append((ctype, payload))
        pos = end + 4
        if ctype == b"IEND":
            break
    if not chunks:
        raise PNGError("PNG has no chunks")
    return chunks


def _unfilter_line(kind: int, line: bytearray, prev: bytes, bpp: int) -> None:
    size = len(line)
    if kind == 0:
        return
    if kind == 1:
        for i in range(bpp, size):
            line[i] = (line[i] + line[i - bpp]) & 0xFF
    elif kind == 2:
        for i in range(size):
            line[i] = (line[i] + prev[i]) & 0xFF
    elif kind == 3:
        for i in range(size):
            left = line[i - bpp] if i >= bpp else 0
            line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
    elif kind == 4:
        for i in range(size):
            left = line[i - bpp] if i >= bpp else 0
            up = prev[i]
            up_left = prev[i - bpp] if i >= bpp else 0
            estimate = up + left - up_left
            dist_left = abs(estimate - left)
            dist_up = abs(estimate - up)
            dist_up_left = abs(estimate - up_left)
            if dist_left <= dist_up and dist_left <= dist_up_left:
                predictor = left
            elif dist_up <= dist_up_left:
                predictor = up
            else:
                predictor = up_left
            line[i] = (line[i] + predictor) & 0xFF
    else:
        raise PNGError("unknown PNG filter type %d" % kind)


def _row_samples(line: bytes, count: int, bit_depth: int) -> List[int]:
    total = count
    if bit_depth == 8:
        return list(line[:total])
    if bit_depth == 16:
        return [(line[2 * i] << 8) | line[2 * i + 1] for i in range(total)]
    mask = (1 << bit_depth) - 1
    out: List[int] = []
    bitpos = 0
    for _ in range(total):
        byte = line[bitpos >> 3]
        shift = 8 - bit_depth - (bitpos & 7)
        out.append((byte >> shift) & mask)
        bitpos += bit_depth
    return out


def _scale(value: int, bit_depth: int) -> int:
    if bit_depth == 8:
        return value
    if bit_depth == 16:
        return value >> 8
    return value * 255 // ((1 << bit_depth) - 1)


def _palette_and_trns(
    chunks: Sequence[Tuple[bytes, bytes]],
) -> Tuple[Optional[List[RGBA]], Optional[bytes]]:
    palette: Optional[List[RGBA]] = None
    trns: Optional[bytes] = None
    for ctype, payload in chunks:
        if ctype == b"PLTE":
            if len(payload) % 3 != 0:
                raise PNGError("PLTE length is not a multiple of 3")
            palette = []
            for i in range(0, len(payload), 3):
                palette.append((payload[i], payload[i + 1], payload[i + 2], 255))
        elif ctype == b"tRNS":
            trns = payload
    return palette, trns


def _make_converter(
    color_type: int,
    bit_depth: int,
    palette: Optional[List[RGBA]],
    trns: Optional[bytes],
) -> Callable[[Sequence[int]], RGBA]:
    if color_type == 3:
        if palette is None:
            raise PNGError("indexed PNG has no PLTE chunk")
        alphas = [255] * len(palette)
        if trns:
            if len(trns) > len(palette):
                raise PNGError("tRNS has more entries than PLTE")
            for index, value in enumerate(trns):
                alphas[index] = value
        table = [(entry[0], entry[1], entry[2], alphas[i]) for i, entry in enumerate(palette)]

        def indexed(samples: Sequence[int]) -> RGBA:
            index = samples[0]
            if index >= len(table):
                raise PNGError("palette index %d is outside PLTE" % index)
            return table[index]

        return indexed

    if color_type == 0:
        transparent = None
        if trns:
            if len(trns) != 2:
                raise PNGError("tRNS for grayscale must hold one 16-bit value")
            transparent = struct.unpack(">H", trns)[0]

        def gray(samples: Sequence[int]) -> RGBA:
            value = samples[0]
            alpha = 0 if transparent is not None and value == transparent else 255
            level = _scale(value, bit_depth)
            return (level, level, level, alpha)

        return gray

    if color_type == 2:
        transparent_rgb = None
        if trns:
            if len(trns) != 6:
                raise PNGError("tRNS for RGB must hold three 16-bit values")
            transparent_rgb = struct.unpack(">HHH", trns)

        def rgb(samples: Sequence[int]) -> RGBA:
            r, g, b = samples[0], samples[1], samples[2]
            alpha = 0 if transparent_rgb is not None and (r, g, b) == transparent_rgb else 255
            return (_scale(r, bit_depth), _scale(g, bit_depth), _scale(b, bit_depth), alpha)

        return rgb

    if color_type == 4:

        def gray_alpha(samples: Sequence[int]) -> RGBA:
            level = _scale(samples[0], bit_depth)
            return (level, level, level, _scale(samples[1], bit_depth))

        return gray_alpha

    if color_type == 6:

        def rgba(samples: Sequence[int]) -> RGBA:
            return (
                _scale(samples[0], bit_depth),
                _scale(samples[1], bit_depth),
                _scale(samples[2], bit_depth),
                _scale(samples[3], bit_depth),
            )

        return rgba

    raise PNGError("unsupported PNG colour type %d" % color_type)


def _decode_pass(
    raw: bytes,
    offset: int,
    pass_width: int,
    pass_height: int,
    color_type: int,
    bit_depth: int,
    x0: int,
    dx: int,
    y0: int,
    dy: int,
    out: bytearray,
    width: int,
    converter: Callable[[Sequence[int]], RGBA],
) -> int:
    channels = CHANNELS[color_type]
    bits_per_pixel = channels * bit_depth
    bpp = max(1, (bits_per_pixel + 7) // 8)
    row_bytes = (pass_width * bits_per_pixel + 7) // 8
    prev = bytes(row_bytes)
    pos = offset
    for py in range(pass_height):
        if pos >= len(raw):
            raise PNGError("image data ended before the last scanline")
        filter_type = raw[pos]
        pos += 1
        line = bytearray(raw[pos : pos + row_bytes])
        if len(line) < row_bytes:
            raise PNGError("truncated scanline")
        pos += row_bytes
        _unfilter_line(filter_type, line, prev, bpp)
        samples = _row_samples(line, pass_width * channels, bit_depth)
        for px in range(pass_width):
            pixel = converter(samples[px * channels : (px + 1) * channels])
            gx = x0 + px * dx
            gy = y0 + py * dy
            target = (gy * width + gx) * 4
            out[target : target + 4] = bytes(pixel)
        prev = line
    return pos - offset


def decode_bytes(data: bytes, verify_crc: bool = True) -> PNGImage:
    """Decode PNG bytes into 8-bit RGBA, checking every chunk CRC32 unless told not to."""
    chunks = _read_chunks(data, verify_crc)
    if chunks[0][0] != b"IHDR":
        raise PNGError("first chunk is not IHDR")
    ihdr = chunks[0][1]
    if len(ihdr) != 13:
        raise PNGError("IHDR has the wrong length")
    width, height, bit_depth, color_type, compression, filter_method, interlace = struct.unpack(
        ">IIBBBBB", ihdr
    )
    if width <= 0 or height <= 0:
        raise PNGError("image has zero width or height")
    if width * height > MAX_PIXELS:
        raise PNGError(
            "image is %dx%d, larger than the %d pixel safety limit" % (width, height, MAX_PIXELS)
        )
    if color_type not in CHANNELS:
        raise PNGError("unsupported PNG colour type %d" % color_type)
    if bit_depth not in VALID_DEPTHS[color_type]:
        raise PNGError("bit depth %d is not valid for colour type %d" % (bit_depth, color_type))
    if compression != 0 or filter_method != 0:
        raise PNGError("unsupported PNG compression or filter method")
    if interlace not in (0, 1):
        raise PNGError("unknown interlace method %d" % interlace)

    palette, trns = _palette_and_trns(chunks)
    converter = _make_converter(color_type, bit_depth, palette, trns)

    data_parts = [payload for ctype, payload in chunks if ctype == b"IDAT"]
    if not data_parts:
        raise PNGError("PNG has no IDAT chunk")
    try:
        raw = zlib.decompress(b"".join(data_parts))
    except zlib.error as exc:
        raise PNGError("could not decompress image data: %s" % exc) from None

    out = bytearray(width * height * 4)
    if interlace == 0:
        _decode_pass(
            raw, 0, width, height, color_type, bit_depth, 0, 1, 0, 1, out, width, converter
        )
    else:
        offset = 0
        for x0, y0, dx, dy in ADAM7:
            pass_width = (width - x0 + dx - 1) // dx if width > x0 else 0
            pass_height = (height - y0 + dy - 1) // dy if height > y0 else 0
            if pass_width == 0 or pass_height == 0:
                continue
            offset += _decode_pass(
                raw,
                offset,
                pass_width,
                pass_height,
                color_type,
                bit_depth,
                x0,
                dx,
                y0,
                dy,
                out,
                width,
                converter,
            )

    gamma = None
    for ctype, payload in chunks:
        if ctype == b"gAMA" and len(payload) == 4:
            gamma = struct.unpack(">I", payload)[0] / 100000.0
    listed_palette = None
    if palette is not None:
        alphas = [entry[3] for entry in palette]
        if trns:
            for index, value in enumerate(trns[: len(palette)]):
                alphas[index] = value
        listed_palette = [
            (entry[0], entry[1], entry[2], alphas[i]) for i, entry in enumerate(palette)
        ]

    return PNGImage(
        width=width,
        height=height,
        rgba=bytes(out),
        source_bit_depth=bit_depth,
        source_color_type=color_type,
        interlaced=bool(interlace),
        palette=listed_palette,
        gamma=gamma,
        file_size=len(data),
        chunk_types=tuple(ctype.decode("latin-1") for ctype, _ in chunks),
    )


def decode_file(path: str, verify_crc: bool = True) -> PNGImage:
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError as exc:
        raise PNGError("could not read %s: %s" % (path, exc)) from None
    image = decode_bytes(data, verify_crc)
    image.file_size = len(data)
    return image


def _chunk(ctype: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(ctype + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + ctype + payload + struct.pack(">I", crc)


def _ihdr(width: int, height: int, bit_depth: int, color_type: int) -> bytes:
    return _chunk(
        b"IHDR",
        struct.pack(">IIBBBBB", width, height, bit_depth, color_type, 0, 0, 0),
    )


def _rows_raw(width: int, height: int, stride: int, data: bytes) -> bytes:
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        raw.extend(data[y * stride : (y + 1) * stride])
    return bytes(raw)


def encode_rgba(width: int, height: int, rgba: bytes, compress_level: int = 9) -> bytes:
    """Encode 8-bit RGBA pixels (top-down, 4 bytes per pixel)."""
    if width <= 0 or height <= 0:
        raise PNGError("image has zero width or height")
    if len(rgba) != width * height * 4:
        raise PNGError("expected %d RGBA bytes, got %d" % (width * height * 4, len(rgba)))
    raw = _rows_raw(width, height, width * 4, rgba)
    header = PNG_SIGNATURE + _ihdr(width, height, 8, 6)
    return header + _chunk(b"IDAT", zlib.compress(raw, compress_level)) + _chunk(b"IEND", b"")


def encode_indexed(
    width: int,
    height: int,
    indices: bytes,
    palette: Sequence[Sequence[int]],
    compress_level: int = 9,
) -> bytes:
    """Encode 8-bit indexed pixels with the given PLTE (RGB or RGBA entries)."""
    if width <= 0 or height <= 0:
        raise PNGError("image has zero width or height")
    if len(indices) != width * height:
        raise PNGError("expected %d palette indices, got %d" % (width * height, len(indices)))
    if not 1 <= len(palette) <= 256:
        raise PNGError("a palette must hold between 1 and 256 colours")
    plte = bytearray()
    alpha = []
    for entry in palette:
        if len(entry) not in (3, 4):
            raise PNGError("palette entries must be RGB or RGBA")
        values = [int(value) for value in entry]
        if any(value < 0 or value > 255 for value in values):
            raise PNGError("palette values must be between 0 and 255")
        plte.extend(bytes(values[:3]))
        alpha.append(values[3] if len(values) == 4 else 255)
    for index in indices:
        if index >= len(palette):
            raise PNGError("pixel index %d is outside the palette" % index)

    raw = _rows_raw(width, height, width, indices)
    body = bytearray(PNG_SIGNATURE)
    body += _ihdr(width, height, 8, 3)
    body += _chunk(b"PLTE", bytes(plte))
    if any(value != 255 for value in alpha):
        last = max(i for i, value in enumerate(alpha) if value != 255)
        body += _chunk(b"tRNS", bytes(alpha[: last + 1]))
    body += _chunk(b"IDAT", zlib.compress(bytes(raw), compress_level))
    body += _chunk(b"IEND", b"")
    return bytes(body)


def write_png(path: str, data: bytes) -> None:
    try:
        with open(path, "wb") as handle:
            handle.write(data)
    except OSError as exc:
        raise PNGError("could not write %s: %s" % (path, exc)) from None


def rgba_at(image: PNGImage, x: int, y: int) -> RGBA:
    return image.pixel(x, y)
