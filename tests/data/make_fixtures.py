"""Regenerate the PNG test fixtures (development only).

Uses pypng and Pillow to produce files written by independent encoders, so the decoder
tests do not simply round-trip this project's own encoder. Not needed to run the tests.

    pip install pypng pillow
    python tests/data/make_fixtures.py
"""

import os
import struct
import zlib

import png
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))


def write(name, rows, **kwargs):
    writer = png.Writer(**kwargs)
    with open(os.path.join(HERE, name), "wb") as handle:
        writer.write(handle, rows)
    print("wrote", name)


def add_trns(path, alphas):
    """Insert a tRNS chunk after PLTE (pypng will not write palette transparency)."""
    with open(path, "rb") as handle:
        data = handle.read()
    chunks = []
    pos = 8
    while pos < len(data):
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        ctype = data[pos + 4 : pos + 8]
        payload = data[pos + 8 : pos + 8 + length]
        chunks.append((ctype, payload))
        pos += 12 + length
    out = bytearray(data[:8])
    for ctype, payload in chunks:
        out += struct.pack(">I", len(payload)) + ctype + payload
        out += struct.pack(">I", zlib.crc32(ctype + payload) & 0xFFFFFFFF)
        if ctype == b"PLTE":
            trns = bytes(alphas)
            out += struct.pack(">I", len(trns)) + b"tRNS" + trns
            out += struct.pack(">I", zlib.crc32(b"tRNS" + trns) & 0xFFFFFFFF)
    with open(path, "wb") as handle:
        handle.write(bytes(out))


def rgb_rows(width=16, height=8):
    return [
        [value for x in range(width) for value in ((x * 16) % 256, y * 32, 128)]
        for y in range(height)
    ]


def rgba_rows(width=16, height=8):
    return [
        [value for x in range(width) for value in ((x * 16) % 256, y * 32, 64, x * 16)]
        for y in range(height)
    ]


def main():
    width, height = 16, 8
    write("rgb8.png", rgb_rows(), width=width, height=height, greyscale=False, bitdepth=8)
    write(
        "rgb8-interlaced.png",
        rgb_rows(),
        width=width,
        height=height,
        greyscale=False,
        bitdepth=8,
        interlace=True,
    )
    write(
        "rgba8.png",
        rgba_rows(),
        width=width,
        height=height,
        greyscale=False,
        alpha=True,
        bitdepth=8,
    )
    write(
        "rgba8-interlaced.png",
        rgba_rows(),
        width=width,
        height=height,
        greyscale=False,
        alpha=True,
        bitdepth=8,
        interlace=True,
    )

    gray8 = [[(x * 16 + y) % 256 for x in range(width)] for y in range(height)]
    write("gray8.png", gray8, width=width, height=height, greyscale=True, bitdepth=8)

    gray1 = [[(x + y) % 2 for x in range(width)] for y in range(height)]
    write("gray1.png", gray1, width=width, height=height, greyscale=True, bitdepth=1)

    gray4 = [[(x + y * 2) % 16 for x in range(width)] for y in range(height)]
    write("gray4.png", gray4, width=width, height=height, greyscale=True, bitdepth=4)

    gray16 = [[x * 4096 + y * 256 for x in range(width)] for y in range(height)]
    write("gray16.png", gray16, width=width, height=height, greyscale=True, bitdepth=16)

    rgb16 = [
        [value for x in range(width) for value in (x * 4096, y * 8192, 65535)]
        for y in range(height)
    ]
    write("rgb16.png", rgb16, width=width, height=height, greyscale=False, bitdepth=16)

    palette = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]
    indices = [[(x + y) % 4 for x in range(width)] for y in range(height)]
    write("palette8.png", indices, width=width, height=height, palette=palette, bitdepth=8)
    add_trns(os.path.join(HERE, "palette8.png"), [255, 255, 255, 64])
    write("palette4.png", indices, width=width, height=height, palette=palette, bitdepth=4)

    # Pillow picks adaptive filters (Sub/Up/Average/Paeth), exercising the unfilter code.
    image = Image.new("RGB", (24, 16))
    for y in range(16):
        for x in range(24):
            image.putpixel((x, y), ((x * 10) % 256, (y * 15) % 256, (x * y) % 256))
    image.save(os.path.join(HERE, "pillow-filters.png"), optimize=True)
    print("wrote pillow-filters.png")

    image = Image.new("L", (24, 16))
    for y in range(16):
        for x in range(24):
            image.putpixel((x, y), (x * 8 + y) % 256)
    image.save(os.path.join(HERE, "pillow-gray.png"), optimize=True)
    print("wrote pillow-gray.png")


if __name__ == "__main__":
    main()
