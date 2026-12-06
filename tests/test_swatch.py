import os

import pytest

from palette_quant.errors import PaletteQuantError
from palette_quant.palettes import parse_gpl
from palette_quant.png import decode_file
from palette_quant.swatch import swatch_rgba, write_swatch

COLORS = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]


class TestSwatchRgba:
    def test_dimensions(self):
        width, height, pixels = swatch_rgba(COLORS, columns=2, cell=4, gap=2)
        assert (width, height) == (14, 14)
        assert len(pixels) == 14 * 14 * 4

    def test_cell_colors(self):
        width, height, pixels = swatch_rgba(COLORS, columns=2, cell=4, gap=2)
        assert pixels[(2 * width + 2) * 4 : (2 * width + 2) * 4 + 4] == bytes((255, 0, 0, 255))
        assert pixels[(2 * width + 8) * 4 : (2 * width + 8) * 4 + 4] == bytes((0, 255, 0, 255))
        assert pixels[(8 * width + 2) * 4 : (8 * width + 2) * 4 + 4] == bytes((0, 0, 255, 255))
        assert pixels[(8 * width + 8) * 4 : (8 * width + 8) * 4 + 4] == bytes((255, 255, 0, 255))

    def test_gap_uses_background(self):
        _width, _height, pixels = swatch_rgba(COLORS, columns=2, cell=4, gap=2)
        assert pixels[0:4] == bytes((24, 24, 28, 255))

    def test_columns_are_clamped_to_color_count(self):
        width, _height, _pixels = swatch_rgba(COLORS, columns=99, cell=2, gap=0)
        assert width == 4 * 2

    def test_empty_palette(self):
        with pytest.raises(PaletteQuantError, match="empty"):
            swatch_rgba([])

    def test_bad_columns(self):
        with pytest.raises(PaletteQuantError, match="columns"):
            swatch_rgba(COLORS, columns=0)

    def test_bad_cell(self):
        with pytest.raises(PaletteQuantError, match="cell"):
            swatch_rgba(COLORS, cell=0)

    def test_bad_gap(self):
        with pytest.raises(PaletteQuantError, match="gap"):
            swatch_rgba(COLORS, gap=-1)


class TestWriteSwatch:
    def test_png(self, tmp_path):
        path = os.path.join(str(tmp_path), "swatch.png")
        write_swatch(path, COLORS, columns=4, cell=3)
        image = decode_file(path)
        assert (image.width, image.height) == (4 * 3 + 5 * 2, 3 + 2 * 2)
        assert image.pixel(2, 2) == (255, 0, 0, 255)

    def test_gpl(self, tmp_path):
        path = os.path.join(str(tmp_path), "swatch.gpl")
        write_swatch(path, COLORS)
        with open(path, encoding="utf-8") as handle:
            colors = parse_gpl(handle.read())
        assert colors == COLORS

    def test_hex(self, tmp_path):
        path = os.path.join(str(tmp_path), "swatch.hex")
        write_swatch(path, COLORS)
        with open(path, encoding="utf-8") as handle:
            lines = [line.strip() for line in handle if line.strip()]
        assert lines == ["#ff0000", "#00ff00", "#0000ff", "#ffff00"]

    def test_txt_is_hex(self, tmp_path):
        path = os.path.join(str(tmp_path), "swatch.txt")
        write_swatch(path, COLORS)
        with open(path, encoding="utf-8") as handle:
            assert handle.read().startswith("#ff0000")

    def test_bad_extension(self, tmp_path):
        with pytest.raises(PaletteQuantError, match="swatch-out"):
            write_swatch(os.path.join(str(tmp_path), "swatch.gif"), COLORS)

    def test_unwritable(self):
        with pytest.raises(PaletteQuantError, match="could not write"):
            write_swatch("/no/such/dir/swatch.hex", COLORS)
