"""PNG chunk CRC32 validation and the --ignore-crc escape hatch."""

from __future__ import annotations

import os
import struct
import zlib

import pytest

from palette_quant.cli import main
from palette_quant.errors import PNGError
from palette_quant.png import decode_bytes, decode_file, encode_rgba, write_png

PIXELS = bytes([255, 0, 0, 255, 0, 255, 0, 255, 0, 0, 255, 255, 255, 255, 255, 255])


def png_bytes(width=2, height=2, pixels=PIXELS):
    return encode_rgba(width, height, pixels)


def chunk_bounds(data, name):
    """Return (payload start, payload end, crc offset) of the first chunk named ``name``."""
    position = 8
    while position + 8 <= len(data):
        length = struct.unpack(">I", data[position : position + 4])[0]
        chunk_type = data[position + 4 : position + 8]
        start = position + 8
        end = start + length
        if chunk_type == name:
            return start, end, end
        position = end + 4
    raise AssertionError("chunk %r not found" % name)


def corrupt_payload(data, name):
    raw = bytearray(data)
    start, end, _crc = chunk_bounds(raw, name)
    raw[start] ^= 0xFF
    return bytes(raw)


def corrupt_crc(data, name):
    raw = bytearray(data)
    _start, _end, crc_offset = chunk_bounds(raw, name)
    raw[crc_offset] ^= 0xFF
    return bytes(raw)


def write(tmp_path, data, name="image.png"):
    path = os.path.join(str(tmp_path), name)
    with open(path, "wb") as handle:
        handle.write(data)
    return path


def test_valid_png_passes_the_check():
    image = decode_bytes(png_bytes())
    assert image.width == 2 and image.rgba == PIXELS


def test_corrupt_idat_payload_is_rejected():
    with pytest.raises(PNGError, match="CRC32 mismatch in 'IDAT'"):
        decode_bytes(corrupt_payload(png_bytes(), b"IDAT"))


def test_corrupt_crc_field_is_rejected():
    with pytest.raises(PNGError, match="stored 0x"):
        decode_bytes(corrupt_crc(png_bytes(), b"IHDR"))


def test_every_chunk_type_is_checked():
    data = png_bytes()
    for name in (b"IHDR", b"IDAT", b"IEND"):
        with pytest.raises(PNGError, match="CRC32"):
            decode_bytes(corrupt_payload(data, name))


def test_ignore_crc_decodes_the_same_bytes():
    damaged = corrupt_crc(png_bytes(), b"IDAT")
    assert decode_bytes(damaged, verify_crc=False).rgba == PIXELS


def test_ignore_crc_still_needs_a_real_png():
    with pytest.raises(PNGError, match="signature"):
        decode_bytes(b"GIF89a............", verify_crc=False)


def test_error_names_the_chunk_and_both_crcs():
    data = corrupt_payload(png_bytes(), b"IDAT")
    with pytest.raises(PNGError) as info:
        decode_bytes(data)
    message = str(info.value)
    assert "stored 0x" in message and "computed 0x" in message
    assert "--ignore-crc" in message


def test_decode_file_checks_by_default(tmp_path):
    path = write(tmp_path, corrupt_payload(png_bytes(), b"IDAT"))
    with pytest.raises(PNGError, match="CRC32"):
        decode_file(path)


def test_written_files_are_self_consistent(tmp_path):
    path = write(tmp_path, b"")
    write_png(path, png_bytes())
    assert decode_file(path).rgba == PIXELS
    assert zlib.crc32(b"") == 0


class TestCli:
    def test_quantize_refuses_a_damaged_file(self, tmp_path, capsys):
        path = write(tmp_path, corrupt_payload(png_bytes(), b"IDAT"), "broken.png")
        out = os.path.join(str(tmp_path), "out.png")
        assert main(["quantize", path, "-o", out, "--palette", "pico8"]) == 1
        captured = capsys.readouterr()
        assert "CRC32" in captured.err
        assert not os.path.exists(out)

    def test_quantize_ignore_crc_writes_the_output(self, tmp_path, capsys):
        path = write(tmp_path, corrupt_crc(png_bytes(), b"IDAT"), "broken.png")
        out = os.path.join(str(tmp_path), "out.png")
        code = main(["quantize", path, "-o", out, "--palette", "pico8", "--ignore-crc"])
        assert code == 0
        assert os.path.exists(out)
        assert decode_file(out).width == 2

    def test_inspect_refuses_a_damaged_file(self, tmp_path, capsys):
        path = write(tmp_path, corrupt_crc(png_bytes(), b"IHDR"), "broken.png")
        assert main(["inspect", path, "--palette", "pico8"]) == 1
        assert "CRC32" in capsys.readouterr().err

    def test_inspect_ignore_crc_reports(self, tmp_path, capsys):
        path = write(tmp_path, corrupt_crc(png_bytes(), b"IHDR"), "broken.png")
        assert main(["inspect", path, "--palette", "pico8", "--ignore-crc"]) == 0
        assert "2x2" in capsys.readouterr().out

    def test_quantize_help_mentions_the_flag(self, capsys):
        with pytest.raises(SystemExit):
            main(["quantize", "--help"])
        assert "--ignore-crc" in capsys.readouterr().out
