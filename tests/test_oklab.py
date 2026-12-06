"""OKLab perceptual metric: conversion, distance and nearest-colour matching."""

from __future__ import annotations

import math

import pytest

from palette_quant.errors import PaletteQuantError
from palette_quant.quantize import (
    METRICS,
    nearest_index,
    nearest_oklab,
    oklab_distance,
    quantize,
    srgb_to_oklab,
)

BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
RED = (255, 0, 0)
GREEN = (0, 255, 0)
BLUE = (0, 0, 255)


def lab(palette):
    return [srgb_to_oklab(color) for color in palette]


class TestConversion:
    def test_white_is_the_top_of_the_lightness_axis(self):
        lightness, axis_a, axis_b = srgb_to_oklab(WHITE)
        assert lightness == pytest.approx(1.0, abs=1e-6)
        assert axis_a == pytest.approx(0.0, abs=1e-6)
        assert axis_b == pytest.approx(0.0, abs=1e-6)

    def test_black_is_the_origin(self):
        assert srgb_to_oklab(BLACK) == pytest.approx((0.0, 0.0, 0.0), abs=1e-9)

    def test_primary_red_matches_published_values(self):
        assert srgb_to_oklab(RED) == pytest.approx((0.6280, 0.2249, 0.1258), abs=1e-4)

    def test_primary_green_matches_published_values(self):
        assert srgb_to_oklab(GREEN) == pytest.approx((0.8664, -0.2339, 0.1795), abs=1e-4)

    def test_primary_blue_matches_published_values(self):
        assert srgb_to_oklab(BLUE) == pytest.approx((0.4520, -0.0325, -0.3115), abs=1e-4)

    def test_greys_have_no_chroma(self):
        for level in (16, 64, 128, 200):
            lightness, axis_a, axis_b = srgb_to_oklab((level, level, level))
            assert axis_a == pytest.approx(0.0, abs=1e-7)
            assert axis_b == pytest.approx(0.0, abs=1e-7)
            assert 0.0 < lightness < 1.0

    def test_lightness_grows_with_grey_level(self):
        levels = [srgb_to_oklab((v, v, v))[0] for v in (0, 32, 64, 128, 192, 255)]
        assert levels == sorted(levels)
        assert levels[0] == 0.0 and levels[-1] == pytest.approx(1.0)

    def test_identical_colours_are_zero_apart(self):
        value = srgb_to_oklab((17, 200, 90))
        assert oklab_distance(value, value) == 0.0

    def test_distance_is_symmetric(self):
        first = srgb_to_oklab((10, 20, 30))
        second = srgb_to_oklab((200, 20, 240))
        assert oklab_distance(first, second) == oklab_distance(second, first)

    def test_distance_is_finite_for_extremes(self):
        assert math.isfinite(oklab_distance(srgb_to_oklab(RED), srgb_to_oklab(BLUE)))


class TestNearest:
    def test_exact_colour_wins(self):
        palette = [BLACK, RED, WHITE]
        assert nearest_oklab(RED, lab(palette)) == 1

    def test_exact_match_short_circuits_the_cache(self):
        palette = [BLACK, WHITE]
        cache = {}
        assert nearest_oklab(WHITE, lab(palette), cache) == 1
        assert cache[WHITE] == 1
        assert nearest_oklab(WHITE, lab(palette), cache) == 1

    def test_oklab_and_rgb_can_disagree_in_the_dark_end(self):
        """A dark blue is nearer to black in sRGB numbers but nearer to dark grey perceptually."""
        palette = [BLACK, (20, 20, 20)]
        color = (0, 0, 28)
        assert nearest_index(color, palette) == 0
        assert nearest_oklab(color, lab(palette)) == 1

    def test_oklab_keeps_mid_grey_between_black_and_white(self):
        palette = [BLACK, WHITE]
        assert nearest_oklab((40, 40, 40), lab(palette)) == 0
        assert nearest_oklab((215, 215, 215), lab(palette)) == 1

    def test_oklab_is_a_known_metric_name(self):
        assert "oklab" in METRICS

    def test_metric_weights_rejects_oklab(self):
        from palette_quant.quantize import metric_weights

        with pytest.raises(PaletteQuantError, match="oklab"):
            metric_weights("oklab")


class TestQuantizeWithOklab:
    def test_quantize_accepts_the_metric(self, image_from):
        image = image_from(bytes([0, 0, 28, 255]), 1, 1)
        result = quantize(image, [BLACK, (20, 20, 20)], metric="oklab")
        assert result.rgba == bytes([20, 20, 20, 255])

    def test_quantize_rgb_stays_the_default(self, image_from):
        image = image_from(bytes([0, 0, 28, 255]), 1, 1)
        result = quantize(image, [BLACK, (20, 20, 20)])
        assert result.rgba == bytes([0, 0, 0, 255])

    def test_quantize_oklab_works_with_dithering(self, image_from, gradient_pixels):
        image = image_from(gradient_pixels, 4, 4)
        result = quantize(image, [BLACK, WHITE], dither="floyd", metric="oklab")
        assert result.rgba[3] == 255
        assert result.exact_pixels <= 16

    def test_quantize_rejects_unknown_metric(self, image_from):
        image = image_from(bytes([0, 0, 0, 255]), 1, 1)
        with pytest.raises(PaletteQuantError, match="unknown colour metric"):
            quantize(image, [BLACK], metric="lab")

    def test_indexed_mode_works_with_oklab(self, image_from):
        image = image_from(bytes([0, 0, 28, 255, 250, 250, 250, 255]), 2, 1)
        result = quantize(image, [BLACK, (20, 20, 20), WHITE], metric="oklab", mode="indexed")
        assert result.indices == bytes([1, 2])
