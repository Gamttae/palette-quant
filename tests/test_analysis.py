import pytest

from palette_quant.analysis import analyze_image, format_bytes, hex_color, render_analysis
from palette_quant.errors import PaletteQuantError

RED = (255, 0, 0, 255)
GREEN = (0, 255, 0, 255)
BLUE = (0, 0, 255, 255)


def square(image_from):
    return image_from(bytes(RED + RED + GREEN + BLUE), 2, 2)


class TestAnalysis:
    def test_basic_counts(self, image_from):
        report = analyze_image(square(image_from), top=3)
        assert report["width"] == 2
        assert report["height"] == 2
        assert report["unique_colors"] == 3
        assert report["unique_rgba"] == 3
        assert report["transparent_pixels"] == 0
        assert report["opaque_pixels"] == 4
        assert "8-bit rgba" in report["format"]

    def test_top_colors(self, image_from):
        report = analyze_image(square(image_from), top=2)
        top = report["top_colors"]
        assert top[0]["hex"] == "#ff0000"
        assert top[0]["count"] == 2
        assert top[0]["share"] == 0.5

    def test_transparency(self, image_from):
        pixels = bytes([255, 0, 0, 255, 0, 0, 0, 10, 0, 255, 0, 128])
        report = analyze_image(image_from(pixels, 3, 1), alpha_threshold=128)
        assert report["transparent_pixels"] == 1
        assert report["opaque_pixels"] == 2

    def test_palette_fit(self, image_from):
        report = analyze_image(square(image_from), palette=[(255, 0, 0), (0, 255, 0)])
        fit = report["palette"]
        assert fit["colors"] == 2
        assert fit["exact_pixels"] == 3
        assert fit["exact_share"] == 0.75
        assert fit["outside_colors"] == 1
        assert fit["used_colors"] == 2
        assert fit["worst_color"] == "#0000ff"
        assert fit["max_distance"] == pytest.approx(255 * 2**0.5)
        assert fit["usage"][0]["hex"] == "#ff0000"
        assert fit["usage"][0]["count"] == 3  # blue ties with green and lands on red
        assert fit["usage"][0]["exact_pixels"] == 2
        assert fit["usage"][1]["count"] == 1
        assert fit["usage"][1]["exact_pixels"] == 1

    def test_mean_distance(self, image_from):
        report = analyze_image(image_from(bytes([255, 0, 0, 255]), 1, 1), palette=[(0, 0, 0)])
        assert report["palette"]["mean_distance"] == pytest.approx(255.0)

    def test_no_palette_section(self, image_from):
        assert "palette" not in analyze_image(square(image_from))

    def test_invalid_threshold(self, image_from):
        with pytest.raises(PaletteQuantError, match="alpha-threshold"):
            analyze_image(square(image_from), alpha_threshold=300)

    def test_empty_palette_rejected(self, image_from):
        with pytest.raises(PaletteQuantError, match="empty"):
            analyze_image(square(image_from), palette=[])


class TestRendering:
    def test_format_bytes(self):
        assert format_bytes(10) == "10 B"
        assert format_bytes(2048) == "2.0 KB"
        assert format_bytes(3 * 1024 * 1024) == "3.0 MB"

    def test_hex_color(self):
        assert hex_color((255, 0, 77)) == "#ff004d"

    def test_render_with_palette(self, image_from):
        text = render_analysis(analyze_image(square(image_from), palette=[(255, 0, 0)]))
        assert "2x2" in text
        assert "palette fit (1 colours)" in text
        assert "exact" in text
        assert "top colours" in text
        assert "#ff0000" in text

    def test_render_without_palette(self, image_from):
        text = render_analysis(analyze_image(square(image_from)))
        assert "palette fit" not in text
        assert "colours" in text

    def test_render_alpha_line(self, image_from):
        pixels = bytes([255, 0, 0, 255, 0, 0, 0, 0])
        text = render_analysis(analyze_image(image_from(pixels, 2, 1)))
        assert "transparent of 2 px" in text
        assert "50.0%" in text
