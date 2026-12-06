import os
import struct
import zlib

import pytest

from palette_quant.errors import PNGError
from palette_quant.png import (
    PNGImage,
    decode_bytes,
    decode_file,
    encode_indexed,
    encode_rgba,
    write_png,
)

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def fixture(name):
    return os.path.join(DATA, name)


def chunk(ctype, payload):
    return (
        struct.pack(">I", len(payload))
        + ctype
        + payload
        + struct.pack(">I", zlib.crc32(ctype + payload) & 0xFFFFFFFF)
    )


def build_png(width, height, bit_depth, color_type, raw, palette=None, trns=None, interlace=0):
    ihdr = struct.pack(">IIBBBBB", width, height, bit_depth, color_type, 0, 0, interlace)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
    if palette is not None:
        data += chunk(b"PLTE", bytes(value for entry in palette for value in entry[:3]))
    if trns is not None:
        data += chunk(b"tRNS", trns)
    data += chunk(b"IDAT", zlib.compress(raw))
    data += chunk(b"IEND", b"")
    return data


def scanlines(rows, filter_types=None):
    output = bytearray()
    for index, row in enumerate(rows):
        kind = 0 if filter_types is None else filter_types[index]
        output.append(kind)
        output.extend(row)
    return bytes(output)


class TestFixtureDecoding:
    def test_rgb8(self):
        image = decode_file(fixture("rgb8.png"))
        assert (image.width, image.height) == (16, 8)
        assert image.source_color_type == 2
        assert image.source_bit_depth == 8
        assert image.color_type_name == "rgb"
        assert image.pixel(0, 0) == (0, 0, 128, 255)
        assert image.pixel(1, 0) == (16, 0, 128, 255)
        assert image.pixel(15, 7) == (240, 224, 128, 255)

    def test_rgba8(self):
        image = decode_file(fixture("rgba8.png"))
        assert image.pixel(0, 0) == (0, 0, 64, 0)
        assert image.pixel(15, 0) == (240, 0, 64, 240)
        assert image.pixel(15, 7) == (240, 224, 64, 240)

    def test_gray8(self):
        image = decode_file(fixture("gray8.png"))
        assert image.color_type_name == "grayscale"
        assert image.pixel(0, 0) == (0, 0, 0, 255)
        assert image.pixel(1, 0) == (16, 16, 16, 255)
        assert image.pixel(15, 7) == (247, 247, 247, 255)

    def test_gray1(self):
        image = decode_file(fixture("gray1.png"))
        assert image.source_bit_depth == 1
        assert image.pixel(0, 0) == (0, 0, 0, 255)
        assert image.pixel(1, 0) == (255, 255, 255, 255)
        assert image.pixel(1, 1) == (0, 0, 0, 255)

    def test_gray4(self):
        image = decode_file(fixture("gray4.png"))
        assert image.source_bit_depth == 4
        assert image.pixel(0, 0) == (0, 0, 0, 255)
        assert image.pixel(1, 0) == (17, 17, 17, 255)
        assert image.pixel(15, 0) == (255, 255, 255, 255)

    def test_gray16_is_downscaled_by_high_byte(self):
        image = decode_file(fixture("gray16.png"))
        assert image.source_bit_depth == 16
        assert image.pixel(0, 0) == (0, 0, 0, 255)
        assert image.pixel(1, 0) == (16, 16, 16, 255)
        assert image.pixel(15, 7) == (247, 247, 247, 255)

    def test_rgb16(self):
        image = decode_file(fixture("rgb16.png"))
        assert image.source_bit_depth == 16
        assert image.pixel(0, 0) == (0, 0, 255, 255)
        assert image.pixel(1, 1) == (16, 32, 255, 255)

    def test_palette8_with_trns(self):
        image = decode_file(fixture("palette8.png"))
        assert image.color_type_name == "indexed"
        assert image.source_bit_depth == 8
        assert image.palette is not None
        assert len(image.palette) == 4
        assert image.pixel(0, 0) == (255, 0, 0, 255)
        assert image.pixel(3, 0) == (255, 255, 0, 64)
        assert image.pixel(0, 1) == (0, 255, 0, 255)

    def test_palette4(self):
        image = decode_file(fixture("palette4.png"))
        assert image.source_bit_depth == 4
        assert image.pixel(3, 0) == (255, 255, 0, 255)
        assert image.pixel(4, 0) == (255, 0, 0, 255)

    def test_pillow_adaptive_filters(self):
        image = decode_file(fixture("pillow-filters.png"))
        for y in (0, 7, 15):
            for x in (0, 1, 11, 23):
                assert image.pixel(x, y) == (
                    (x * 10) % 256,
                    (y * 15) % 256,
                    (x * y) % 256,
                    255,
                )

    def test_pillow_gray(self):
        image = decode_file(fixture("pillow-gray.png"))
        assert image.pixel(5, 3) == (43, 43, 43, 255)

    def test_interlaced_matches_progressive(self):
        progressive = decode_file(fixture("rgb8.png"))
        interlaced = decode_file(fixture("rgb8-interlaced.png"))
        assert interlaced.interlaced is True
        assert interlaced.rgba == progressive.rgba

    def test_interlaced_rgba_matches_progressive(self):
        progressive = decode_file(fixture("rgba8.png"))
        interlaced = decode_file(fixture("rgba8-interlaced.png"))
        assert interlaced.interlaced is True
        assert interlaced.rgba == progressive.rgba

    def test_metadata(self):
        image = decode_file(fixture("rgb8.png"))
        assert image.file_size > 0
        assert "IHDR" in image.chunk_types
        assert "IDAT" in image.chunk_types
        assert image.gamma is None

    def test_pixel_count_and_rows(self):
        image = decode_file(fixture("rgb8.png"))
        assert image.pixel_count == 128
        assert len(image.rows()) == 8
        assert len(image.rows()[0]) == 16 * 4


class TestManualFilters:
    def expected(self, raw_pixels, width, height):
        return decode_bytes(build_png(width, height, 8, 2, scanlines(raw_pixels)))

    def test_filter_none(self):
        image = self.expected([[10, 20, 30, 40, 50, 60]], 2, 1)
        assert image.pixel(0, 0) == (10, 20, 30, 255)
        assert image.pixel(1, 0) == (40, 50, 60, 255)

    def test_filter_sub(self):
        raw = bytes([1, 10, 20, 30, 30, 30, 30])
        image = decode_bytes(build_png(2, 1, 8, 2, raw))
        assert image.pixel(0, 0) == (10, 20, 30, 255)
        assert image.pixel(1, 0) == (40, 50, 60, 255)

    def test_filter_up(self):
        raw = bytes([0, 10, 20, 30, 2, 5, 5, 5])
        image = decode_bytes(build_png(1, 2, 8, 2, raw))
        assert image.pixel(0, 0) == (10, 20, 30, 255)
        assert image.pixel(0, 1) == (15, 25, 35, 255)

    def test_filter_average(self):
        raw = bytes([3, 10, 20, 30, 35, 45, 55])
        image = decode_bytes(build_png(2, 1, 8, 2, raw))
        assert image.pixel(0, 0) == (10, 20, 30, 255)
        assert image.pixel(1, 0) == (40, 55, 70, 255)

    def test_filter_paeth_first_row_behaves_like_sub(self):
        raw = bytes([4, 10, 20, 30, 30, 30, 30])
        image = decode_bytes(build_png(2, 1, 8, 2, raw))
        assert image.pixel(1, 0) == (40, 50, 60, 255)

    def test_filter_paeth_with_upper_row(self):
        # Row 1 bytes 8,10,12 with left=0, up=4, up-left=0 -> Paeth picks up (4).
        raw = bytes([0, 0, 0, 0, 4, 4, 4, 4, 4, 8, 10, 12])
        image = decode_bytes(build_png(1, 3, 8, 2, raw))
        assert image.pixel(0, 0) == (0, 0, 0, 255)
        assert image.pixel(0, 1) == (4, 4, 4, 255)
        assert image.pixel(0, 2) == (12, 14, 16, 255)

    def test_unknown_filter(self):
        with pytest.raises(PNGError, match="unknown PNG filter"):
            decode_bytes(build_png(1, 1, 8, 2, bytes([9, 1, 2, 3])))


class TestManualFormats:
    def test_gray_2bit(self):
        raw = bytes([0, 0b00011011])  # 0, 1, 2, 3 packed MSB first
        image = decode_bytes(build_png(4, 1, 2, 0, raw))
        assert image.pixel(0, 0)[0] == 0
        assert image.pixel(1, 0)[0] == 85
        assert image.pixel(2, 0)[0] == 170
        assert image.pixel(3, 0)[0] == 255

    def test_gray_alpha_8bit(self):
        raw = bytes([0, 200, 10])
        image = decode_bytes(build_png(1, 1, 8, 4, raw))
        assert image.pixel(0, 0) == (200, 200, 200, 10)

    def test_rgba_16bit(self):
        raw = bytes([0, 0x12, 0x34, 0x56, 0x78, 0x9A, 0xBC, 0xDE, 0xF0])
        image = decode_bytes(build_png(1, 1, 16, 6, raw))
        assert image.pixel(0, 0) == (0x12, 0x56, 0x9A, 0xDE)

    def test_gray_trns(self):
        raw = bytes([0, 7])
        image = decode_bytes(build_png(1, 1, 8, 0, raw, trns=struct.pack(">H", 7)))
        assert image.pixel(0, 0) == (7, 7, 7, 0)

    def test_rgb_trns(self):
        raw = bytes([0, 1, 2, 3])
        trns = struct.pack(">HHH", 1, 2, 3)
        image = decode_bytes(build_png(1, 1, 8, 2, raw, trns=trns))
        assert image.pixel(0, 0) == (1, 2, 3, 0)

    def test_palette_index_out_of_range(self):
        raw = bytes([0, 2])
        data = build_png(1, 1, 8, 3, raw, palette=[(0, 0, 0), (255, 0, 0)])
        with pytest.raises(PNGError, match="palette index"):
            decode_bytes(data)

    def test_indexed_without_palette(self):
        with pytest.raises(PNGError, match="no PLTE"):
            decode_bytes(build_png(1, 1, 8, 3, bytes([0, 0])))

    def test_gamma_is_read(self):
        data = build_png(1, 1, 8, 2, bytes([0, 1, 2, 3]))
        gamma = chunk(b"gAMA", struct.pack(">I", 45455))
        data = data[:33] + gamma + data[33:]
        assert decode_bytes(data).gamma == pytest.approx(0.45455)


class TestErrors:
    def test_not_png(self):
        with pytest.raises(PNGError, match="signature"):
            decode_bytes(b"GIF89a............")

    def test_too_short(self):
        with pytest.raises(PNGError, match="too short"):
            decode_bytes(b"abc")

    def test_empty(self):
        with pytest.raises(PNGError, match="too short"):
            decode_bytes(b"")

    def test_truncated_chunk(self):
        data = build_png(1, 1, 8, 2, bytes([0, 1, 2, 3]))
        with pytest.raises(PNGError, match="truncated"):
            decode_bytes(data[:-1])

    def test_zero_width(self):
        ihdr = struct.pack(">IIBBBBB", 0, 1, 8, 2, 0, 0, 0)
        data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IEND", b"")
        with pytest.raises(PNGError, match="zero width"):
            decode_bytes(data)

    def test_unsupported_color_type(self):
        with pytest.raises(PNGError, match="colour type"):
            decode_bytes(build_png(1, 1, 8, 5, bytes([0, 1, 2, 3])))

    def test_invalid_bit_depth(self):
        with pytest.raises(PNGError, match="not valid for colour type"):
            decode_bytes(build_png(1, 1, 4, 2, bytes([0, 1, 2, 3])))

    def test_missing_idat(self):
        ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
        data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IEND", b"")
        with pytest.raises(PNGError, match="no IDAT"):
            decode_bytes(data)

    def test_bad_compression(self):
        ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
        data = (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", b"not zlib")
            + chunk(b"IEND", b"")
        )
        with pytest.raises(PNGError, match="decompress"):
            decode_bytes(data)

    def test_pixel_limit(self):
        ihdr = struct.pack(">IIBBBBB", 100000, 100000, 8, 2, 0, 0, 0)
        data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IEND", b"")
        with pytest.raises(PNGError, match="safety limit"):
            decode_bytes(data)

    def test_missing_file(self):
        with pytest.raises(PNGError, match="could not read"):
            decode_file("/no/such/image.png")

    def test_short_scanline(self):
        with pytest.raises(PNGError, match="truncated scanline"):
            decode_bytes(build_png(4, 4, 8, 2, bytes([0, 1, 2, 3])))


class TestEncoding:
    def test_rgba_roundtrip(self):
        pixels = bytes([255, 0, 0, 255, 0, 255, 0, 128, 0, 0, 255, 0])
        data = encode_rgba(3, 1, pixels)
        image = decode_bytes(data)
        assert (image.width, image.height) == (3, 1)
        assert image.source_color_type == 6
        assert image.rgba == pixels

    def test_rgba_roundtrip_larger(self):
        width, height = 5, 4
        pixels = bytes((index * 7) % 256 for index in range(width * height) for _ in range(4))
        image = decode_bytes(encode_rgba(width, height, pixels))
        assert image.rgba == pixels

    def test_compress_level_zero(self):
        pixels = bytes([1, 2, 3, 4] * 4)
        image = decode_bytes(encode_rgba(2, 2, pixels, compress_level=0))
        assert image.rgba == pixels

    def test_wrong_rgba_length(self):
        with pytest.raises(PNGError, match="expected"):
            encode_rgba(2, 2, b"\x00\x00\x00\x00")

    def test_zero_size(self):
        with pytest.raises(PNGError, match="zero width"):
            encode_rgba(0, 1, b"")

    def test_indexed_roundtrip_with_alpha(self):
        palette = [(255, 0, 0), (0, 255, 0), (0, 0, 255, 100)]
        indices = bytes([0, 1, 2, 1])
        image = decode_bytes(encode_indexed(4, 1, indices, palette))
        assert image.color_type_name == "indexed"
        assert image.pixel(0, 0) == (255, 0, 0, 255)
        assert image.pixel(1, 0) == (0, 255, 0, 255)
        assert image.pixel(2, 0) == (0, 0, 255, 100)
        assert image.palette == [(255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 100)]

    def test_indexed_without_alpha_has_no_trns(self):
        data = encode_indexed(2, 1, bytes([0, 1]), [(1, 2, 3), (4, 5, 6)])
        assert b"tRNS" not in data

    def test_indexed_wrong_length(self):
        with pytest.raises(PNGError, match="palette indices"):
            encode_indexed(2, 2, bytes([0]), [(0, 0, 0)])

    def test_indexed_empty_palette(self):
        with pytest.raises(PNGError, match="between 1 and 256"):
            encode_indexed(1, 1, bytes([0]), [])

    def test_indexed_too_many_colors(self):
        palette = [(0, 0, 0)] * 257
        with pytest.raises(PNGError, match="between 1 and 256"):
            encode_indexed(1, 1, bytes([0]), palette)

    def test_index_outside_palette(self):
        with pytest.raises(PNGError, match="outside the palette"):
            encode_indexed(1, 1, bytes([5]), [(0, 0, 0)])

    def test_bad_palette_entry(self):
        with pytest.raises(PNGError, match="RGB or RGBA"):
            encode_indexed(1, 1, bytes([0]), [(1, 2)])

    def test_palette_value_range(self):
        with pytest.raises(PNGError, match="between 0 and 255"):
            encode_indexed(1, 1, bytes([0]), [(300, 0, 0)])

    def test_write_png(self, tmp_path):
        path = os.path.join(str(tmp_path), "out.png")
        pixels = bytes([9, 8, 7, 255])
        write_png(path, encode_rgba(1, 1, pixels))
        assert decode_file(path).rgba == pixels

    def test_write_png_error(self):
        with pytest.raises(PNGError, match="could not write"):
            write_png("/no/such/dir/out.png", encode_rgba(1, 1, bytes(4)))

    def test_png_image_defaults(self):
        image = PNGImage(width=1, height=1, rgba=bytes(4))
        assert image.pixel_count == 1
        assert image.color_type_name == "rgba"
        assert image.pixel(0, 0) == (0, 0, 0, 0)
