import os

import pytest

from palette_quant.png import decode_bytes, encode_rgba, write_png


@pytest.fixture
def make_png(tmp_path):
    def _make(pixels, width, height, name="image.png"):
        path = os.path.join(str(tmp_path), name)
        write_png(path, encode_rgba(width, height, bytes(pixels)))
        return path

    return _make


@pytest.fixture
def image_from():
    def _make(pixels, width, height):
        return decode_bytes(encode_rgba(width, height, bytes(pixels)))

    return _make


@pytest.fixture
def gradient_pixels():
    """4x4 opaque image with a red/green/blue gradient and one transparent pixel."""
    pixels = bytearray()
    for y in range(4):
        for x in range(4):
            pixels.extend((x * 60, y * 60, 128, 0 if (x, y) == (3, 3) else 255))
    return bytes(pixels)
