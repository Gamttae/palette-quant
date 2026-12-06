import pytest

from palette_quant.errors import PaletteQuantError
from palette_quant.quantize import (
    BAYER4,
    BAYER8,
    clamp_byte,
    collect_colors,
    median_cut,
    metric_weights,
    nearest_index,
    palette_from_image,
    quantize,
)

RED = (255, 0, 0)
GREEN = (0, 255, 0)
BLUE = (0, 0, 255)
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)


class TestNearest:
    def test_exact_match(self):
        assert nearest_index((255, 0, 0), [BLACK, RED]) == 1

    def test_nearest_wins(self):
        assert nearest_index((10, 10, 10), [BLACK, WHITE]) == 0
        assert nearest_index((200, 200, 200), [BLACK, WHITE]) == 1

    def test_tie_goes_to_first(self):
        assert nearest_index((0, 0, 255), [RED, GREEN]) == 0

    def test_cache_is_used(self):
        cache = {}
        assert nearest_index((1, 2, 3), [BLACK, WHITE], cache=cache) == 0
        assert cache[(1, 2, 3)] == 0
        assert nearest_index((1, 2, 3), [BLACK, WHITE], cache=cache) == 0

    def test_weighted_metric_can_flip_the_choice(self):
        palette = [RED, GREEN]
        color = (250, 200, 0)
        assert nearest_index(color, palette, metric_weights("rgb")) == 0
        assert nearest_index(color, palette, metric_weights("weighted")) == 1

    def test_metric_names(self):
        assert metric_weights("rgb") == (1, 1, 1)
        assert metric_weights("weighted") == (2, 4, 3)
        with pytest.raises(PaletteQuantError, match="unknown colour metric"):
            metric_weights("lab")

    def test_clamp(self):
        assert clamp_byte(-5) == 0
        assert clamp_byte(0) == 0
        assert clamp_byte(127.4) == 127
        assert clamp_byte(127.6) == 128
        assert clamp_byte(999) == 255


class TestCollect:
    def test_counts_opaque_colors(self):
        rgba = bytes([255, 0, 0, 255, 255, 0, 0, 255, 0, 255, 0, 255])
        counts = collect_colors(rgba, alpha_threshold=128)
        assert counts == {RED: 2, GREEN: 1}

    def test_threshold_excludes_transparent(self):
        rgba = bytes([255, 0, 0, 10])
        with pytest.raises(PaletteQuantError, match="no opaque pixels"):
            collect_colors(rgba, alpha_threshold=128)

    def test_empty_image(self):
        with pytest.raises(PaletteQuantError, match="no pixels"):
            collect_colors(b"")

    def test_sampling_keeps_subset(self):
        rgba = bytes(value for index in range(100) for value in (index, 0, 0, 255))
        counts = collect_colors(rgba, max_samples=10)
        assert sum(counts.values()) <= 10
        assert all(color[0] % 10 == 0 for color in counts)


class TestMedianCut:
    def test_single_color(self):
        assert median_cut({(10, 20, 30): 5}, 4) == [(10, 20, 30)]

    def test_two_colors_two_slots(self):
        palette = median_cut({RED: 10, BLUE: 5}, 2)
        assert set(palette) == {RED, BLUE}

    def test_respects_count(self):
        colors = {(value, 0, 0): value + 1 for value in range(20)}
        assert len(median_cut(colors, 5)) == 5

    def test_fewer_unique_than_requested(self):
        colors = {RED: 1, GREEN: 1}
        assert len(median_cut(colors, 16)) == 2

    def test_deterministic(self):
        colors = {
            (value * 7 % 256, value * 3 % 256, value * 5 % 256): value + 1 for value in range(50)
        }
        assert median_cut(colors, 8) == median_cut(colors, 8)

    def test_most_common_first(self):
        palette = median_cut({RED: 100, GREEN: 1, BLUE: 1}, 3)
        assert palette[0] == RED

    def test_average_is_weighted(self):
        palette = median_cut({(0, 0, 0): 3, (255, 255, 255): 1}, 1)
        assert palette == [(64, 64, 64)]

    def test_256_colors_allowed(self):
        colors = {(value, value, value): 1 for value in range(256)}
        assert len(median_cut(colors, 256)) == 256

    def test_invalid_count(self):
        with pytest.raises(PaletteQuantError, match="at least 1"):
            median_cut({RED: 1}, 0)
        with pytest.raises(PaletteQuantError, match="cannot exceed"):
            median_cut({RED: 1}, 257)

    def test_empty(self):
        with pytest.raises(PaletteQuantError, match="no colours"):
            median_cut({}, 4)


class TestPaletteFromImage:
    def test_extracts_requested_colors(self, image_from):
        pixels = bytes([255, 0, 0, 255, 0, 255, 0, 255, 0, 0, 255, 255, 255, 255, 255, 255])
        image = image_from(pixels, 4, 1)
        palette = palette_from_image(image, 3)
        assert len(palette) <= 3
        assert all(isinstance(color, tuple) and len(color) == 3 for color in palette)

    def test_skips_transparent(self):
        pixels = bytes([255, 0, 0, 255, 0, 0, 0, 0])
        image = decode_image(pixels, 2, 1)
        assert palette_from_image(image, 4) == [RED]


def decode_image(pixels, width, height):
    from palette_quant.png import decode_bytes, encode_rgba

    return decode_bytes(encode_rgba(width, height, bytes(pixels)))


class TestQuantize:
    def test_exact_mapping(self, image_from):
        image = image_from(bytes([255, 0, 0, 255, 0, 0, 255, 255]), 2, 1)
        result = quantize(image, [RED, BLUE])
        assert result.rgba == bytes([255, 0, 0, 255, 0, 0, 255, 255])
        assert result.exact_pixels == 2
        assert result.indices is None

    def test_partial_alpha_is_preserved(self, image_from):
        image = image_from(bytes([250, 10, 10, 200]), 1, 1)
        result = quantize(image, [RED])
        assert result.rgba == bytes([255, 0, 0, 200])

    def test_alpha_threshold_makes_pixels_transparent(self, image_from):
        image = image_from(bytes([255, 0, 0, 10, 255, 0, 0, 200]), 2, 1)
        result = quantize(image, [RED], alpha_threshold=128)
        assert result.rgba == bytes([0, 0, 0, 0, 255, 0, 0, 200])
        assert result.transparent_pixels == 1
        assert result.opaque_pixels == 1

    def test_alpha_threshold_zero_keeps_everything(self, image_from):
        image = image_from(bytes([255, 0, 0, 0]), 1, 1)
        result = quantize(image, [RED], alpha_threshold=0)
        assert result.rgba == bytes([255, 0, 0, 0])
        assert result.transparent_pixels == 0

    def test_bayer4_is_deterministic_and_in_palette(self, image_from, gradient_pixels):
        image = image_from(gradient_pixels, 4, 4)
        first = quantize(image, [RED, GREEN, BLUE, BLACK, WHITE], dither="bayer4")
        second = quantize(image, [RED, GREEN, BLUE, BLACK, WHITE], dither="bayer4")
        assert first.rgba == second.rgba
        allowed = {RED, GREEN, BLUE, BLACK, WHITE}
        for index in range(16):
            pixel = tuple(first.rgba[index * 4 : index * 4 + 3])
            if first.rgba[index * 4 + 3]:
                assert pixel in allowed

    def test_bayer8_differs_from_none(self, image_from):
        # 128 grey sits on the black/white boundary, so the Bayer offset flips it.
        image = image_from(bytes([128, 128, 128, 255] * 16), 4, 4)
        palette = [BLACK, WHITE]
        plain = quantize(image, palette, dither="none")
        bayer = quantize(image, palette, dither="bayer8")
        assert plain.rgba != bayer.rgba

    def test_strength_zero_equals_none(self, image_from, gradient_pixels):
        image = image_from(gradient_pixels, 4, 4)
        palette = [BLACK, WHITE]
        plain = quantize(image, palette, dither="none")
        bayer = quantize(image, palette, dither="bayer4", strength=0)
        assert plain.rgba == bayer.rgba

    def test_floyd_differs_from_none(self, image_from, gradient_pixels):
        image = image_from(gradient_pixels, 4, 4)
        palette = [BLACK, WHITE]
        plain = quantize(image, palette, dither="none")
        floyd = quantize(image, palette, dither="floyd")
        assert plain.rgba != floyd.rgba

    def test_serpentine_changes_the_result(self, image_from, gradient_pixels):
        image = image_from(gradient_pixels, 4, 4)
        palette = [BLACK, WHITE]
        forward = quantize(image, palette, dither="floyd", serpentine=False)
        serpentine = quantize(image, palette, dither="floyd", serpentine=True)
        assert forward.rgba != serpentine.rgba

    def test_floyd_keeps_transparency(self, image_from):
        pixels = bytes([100, 100, 100, 255, 0, 0, 0, 0])
        image = image_from(pixels, 2, 1)
        result = quantize(image, [BLACK], dither="floyd")
        assert result.rgba[3] == 255
        assert result.rgba[7] == 0

    def test_weighted_metric_changes_mapping(self, image_from):
        pixels = bytes([250, 200, 0, 255])
        image = image_from(pixels, 1, 1)
        palette = [RED, GREEN]
        assert quantize(image, palette, metric="rgb").rgba == bytes([255, 0, 0, 255])
        assert quantize(image, palette, metric="weighted").rgba == bytes([0, 255, 0, 255])

    def test_indexed_output(self, image_from):
        image = image_from(bytes([255, 0, 0, 255, 0, 0, 255, 255]), 2, 1)
        result = quantize(image, [RED, BLUE], mode="indexed")
        assert result.indices == bytes([0, 1])
        assert result.output_palette == [(255, 0, 0, 255), (0, 0, 255, 255)]
        assert result.transparent_index is None

    def test_indexed_transparency_gets_an_extra_entry(self, image_from):
        image = image_from(bytes([255, 0, 0, 255, 255, 0, 0, 0]), 2, 1)
        result = quantize(image, [RED], mode="indexed")
        assert result.transparent_index == 1
        assert result.indices == bytes([0, 1])
        assert result.output_palette == [(255, 0, 0, 255), (0, 0, 0, 0)]

    def test_indexed_full_palette_cannot_hold_transparency(self, image_from):
        image = image_from(bytes([255, 0, 0, 255, 0, 0, 0, 0]), 2, 1)
        palette = [(index, index, index) for index in range(256)]
        with pytest.raises(PaletteQuantError, match="transparency"):
            quantize(image, palette, mode="indexed")

    def test_unknown_dither(self, image_from):
        image = image_from(bytes(4), 1, 1)
        with pytest.raises(PaletteQuantError, match="unknown dither"):
            quantize(image, [BLACK], dither="random")

    def test_unknown_mode(self, image_from):
        image = image_from(bytes(4), 1, 1)
        with pytest.raises(PaletteQuantError, match="output mode"):
            quantize(image, [BLACK], mode="gif")

    def test_bad_strength(self, image_from):
        image = image_from(bytes(4), 1, 1)
        with pytest.raises(PaletteQuantError, match="dither-strength"):
            quantize(image, [BLACK], strength=300)

    def test_bad_alpha_threshold(self, image_from):
        image = image_from(bytes(4), 1, 1)
        with pytest.raises(PaletteQuantError, match="alpha-threshold"):
            quantize(image, [BLACK], alpha_threshold=-1)

    def test_empty_palette(self, image_from):
        image = image_from(bytes(4), 1, 1)
        with pytest.raises(PaletteQuantError, match="empty"):
            quantize(image, [])

    def test_palette_is_copied(self, image_from):
        image = image_from(bytes(4), 1, 1)
        palette = [BLACK]
        result = quantize(image, palette)
        result.palette.append(RED)
        assert len(palette) == 1

    def test_bayer_matrices_have_unique_values(self):
        assert sorted(value for row in BAYER4 for value in row) == list(range(16))
        assert sorted(value for row in BAYER8 for value in row) == list(range(64))
