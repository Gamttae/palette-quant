import json
import os

import pytest

from palette_quant import __version__
from palette_quant.cli import main
from palette_quant.palettes import get_preset, parse_hex
from palette_quant.png import decode_file

PIXELS = bytes(
    [
        255,
        0,
        0,
        255,
        250,
        250,
        250,
        255,
        0,
        255,
        0,
        255,
        0,
        0,
        255,
        128,
    ]
)


def run(capsys, *args):
    code = main(list(args))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


class TestPalettesCommand:
    def test_text(self, capsys):
        code, out, err = run(capsys, "palettes")
        assert code == 0
        assert "pico8" in out
        assert "endesga32" in out
        assert err == ""

    def test_json(self, capsys):
        code, out, _ = run(capsys, "palettes", "--json")
        assert code == 0
        payload = json.loads(out)
        assert payload["gameboy"] == [list(color) for color in get_preset("gameboy")]


class TestInspectCommand:
    def test_text(self, capsys, make_png):
        path = make_png(PIXELS, 4, 1)
        code, out, _ = run(capsys, "inspect", path, "--palette", "pico8")
        assert code == 0
        assert "4x1" in out
        assert "palette fit" in out
        assert "top colours" in out

    def test_without_palette(self, capsys, make_png):
        path = make_png(PIXELS, 4, 1)
        code, out, _ = run(capsys, "inspect", path)
        assert code == 0
        assert "palette fit" not in out
        assert "colours" in out

    def test_json(self, capsys, make_png):
        path = make_png(PIXELS, 4, 1)
        code, out, _ = run(capsys, "inspect", path, "--palette", "gameboy", "--json")
        assert code == 0
        payload = json.loads(out)
        assert payload["width"] == 4
        assert payload["palette"]["colors"] == 4
        assert payload["top_colors"][0]["hex"] == "#ff0000"

    def test_colors_option(self, capsys, make_png):
        path = make_png(PIXELS, 4, 1)
        code, out, _ = run(capsys, "inspect", path, "--colors", "2", "--json")
        assert code == 0
        assert json.loads(out)["palette"]["colors"] == 2

    def test_alpha_threshold(self, capsys, make_png):
        path = make_png(PIXELS, 4, 1)
        _code, out, _ = run(capsys, "inspect", path, "--alpha-threshold", "200", "--json")
        payload = json.loads(out)
        assert payload["transparent_pixels"] == 1

    def test_missing_file(self, capsys):
        code, _out, err = run(capsys, "inspect", "/no/such.png")
        assert code == 1
        assert "could not read" in err


class TestQuantizeCommand:
    def test_preset_rgba(self, capsys, make_png, tmp_path):
        source = make_png(PIXELS, 4, 1, name="in.png")
        out = os.path.join(str(tmp_path), "out.png")
        code, text, err = run(capsys, "quantize", source, "--palette", "gameboy", "-o", out)
        assert code == 0
        assert "in.png ->" in text
        assert err == ""
        image = decode_file(out)
        allowed = set(get_preset("gameboy"))
        for index in range(4):
            pixel = image.rgba[index * 4 : index * 4 + 3]
            if image.rgba[index * 4 + 3]:
                assert tuple(pixel) in allowed

    def test_indexed_output(self, capsys, make_png, tmp_path):
        source = make_png(PIXELS, 4, 1)
        out = os.path.join(str(tmp_path), "indexed.png")
        code, _text, _ = run(
            capsys, "quantize", source, "--palette", "pico8", "--format", "indexed", "-o", out
        )
        assert code == 0
        image = decode_file(out)
        assert image.color_type_name == "indexed"
        assert image.palette is not None

    def test_indexed_keeps_transparency(self, capsys, make_png, tmp_path):
        source = make_png(PIXELS, 4, 1)
        out = os.path.join(str(tmp_path), "indexed.png")
        run(
            capsys,
            "quantize",
            source,
            "--palette",
            "pico8",
            "--format",
            "indexed",
            "--alpha-threshold",
            "200",
            "-o",
            out,
        )
        image = decode_file(out)
        assert image.pixel(3, 0)[3] == 0

    def test_colors_extraction(self, capsys, make_png, tmp_path):
        source = make_png(PIXELS, 4, 1)
        out = os.path.join(str(tmp_path), "auto.png")
        code, text, _ = run(capsys, "quantize", source, "--colors", "3", "-o", out)
        assert code == 0
        assert "3 colours" in text
        assert decode_file(out).width == 4

    def test_palette_file(self, capsys, make_png, tmp_path):
        source = make_png(PIXELS, 4, 1)
        palette_path = os.path.join(str(tmp_path), "mine.hex")
        with open(palette_path, "w", encoding="utf-8") as handle:
            handle.write("#ff0000\n#00ff00\n")
        out = os.path.join(str(tmp_path), "out.png")
        code, _text, _ = run(capsys, "quantize", source, "--palette-file", palette_path, "-o", out)
        assert code == 0
        allowed = {(255, 0, 0), (0, 255, 0)}
        image = decode_file(out)
        for index in range(4):
            if image.rgba[index * 4 + 3]:
                assert tuple(image.rgba[index * 4 : index * 4 + 3]) in allowed

    def test_inline_hex_palette(self, capsys, make_png, tmp_path):
        source = make_png(PIXELS, 4, 1)
        out = os.path.join(str(tmp_path), "out.png")
        code, _text, _ = run(capsys, "quantize", source, "--palette", "#ff0000,#0000ff", "-o", out)
        assert code == 0

    @pytest.mark.parametrize("mode", ["none", "bayer4", "bayer8", "floyd"])
    def test_dither_modes(self, capsys, make_png, tmp_path, mode):
        source = make_png(PIXELS, 4, 1)
        out = os.path.join(str(tmp_path), "out-%s.png" % mode)
        code, _text, _ = run(
            capsys, "quantize", source, "--palette", "pico8", "--dither", mode, "-o", out
        )
        assert code == 0
        assert os.path.exists(out)

    def test_no_serpentine(self, capsys, make_png, tmp_path):
        source = make_png(PIXELS, 4, 1)
        out = os.path.join(str(tmp_path), "out.png")
        code, _text, _ = run(
            capsys,
            "quantize",
            source,
            "--palette",
            "pico8",
            "--dither",
            "floyd",
            "--no-serpentine",
            "-o",
            out,
        )
        assert code == 0

    def test_quiet(self, capsys, make_png, tmp_path):
        source = make_png(PIXELS, 4, 1)
        out = os.path.join(str(tmp_path), "out.png")
        code, text, _ = run(capsys, "quantize", source, "--palette", "pico8", "-o", out, "-q")
        assert code == 0
        assert text == ""

    def test_batch_into_directory(self, capsys, make_png, tmp_path):
        first = make_png(PIXELS, 4, 1, name="one.png")
        second = make_png(PIXELS, 4, 1, name="two.png")
        out_dir = os.path.join(str(tmp_path), "out")
        code, text, _ = run(
            capsys, "quantize", first, second, "--palette", "gameboy", "-o", out_dir
        )
        assert code == 0
        assert os.path.exists(os.path.join(out_dir, "one-quant.png"))
        assert os.path.exists(os.path.join(out_dir, "two-quant.png"))

    def test_single_into_directory(self, capsys, make_png, tmp_path):
        source = make_png(PIXELS, 4, 1, name="solo.png")
        out_dir = os.path.join(str(tmp_path), "out")
        code, _text, _ = run(capsys, "quantize", source, "--palette", "gameboy", "-o", out_dir)
        assert code == 0
        assert os.path.exists(os.path.join(out_dir, "solo-quant.png"))

    def test_swatch_png(self, capsys, make_png, tmp_path):
        source = make_png(PIXELS, 4, 1)
        out = os.path.join(str(tmp_path), "out.png")
        swatch = os.path.join(str(tmp_path), "swatch.png")
        code, text, _ = run(
            capsys,
            "quantize",
            source,
            "--palette",
            "pico8",
            "-o",
            out,
            "--swatch-out",
            swatch,
        )
        assert code == 0
        assert "swatch" in text
        assert decode_file(swatch).width > 0

    def test_swatch_hex(self, capsys, make_png, tmp_path):
        source = make_png(PIXELS, 4, 1)
        out = os.path.join(str(tmp_path), "out.png")
        swatch = os.path.join(str(tmp_path), "swatch.hex")
        run(capsys, "quantize", source, "--palette", "gameboy", "-o", out, "--swatch-out", swatch)
        with open(swatch, encoding="utf-8") as handle:
            assert len(parse_hex(handle.read())) == 4

    def test_alpha_threshold_option(self, capsys, make_png, tmp_path):
        source = make_png(PIXELS, 4, 1)
        out = os.path.join(str(tmp_path), "out.png")
        run(capsys, "quantize", source, "--palette", "pico8", "--alpha-threshold", "0", "-o", out)
        image = decode_file(out)
        assert image.pixel(3, 0)[3] == 128

    def test_missing_palette(self, capsys, make_png, tmp_path):
        source = make_png(PIXELS, 4, 1)
        code, _text, err = run(capsys, "quantize", source, "-o", str(tmp_path / "o.png"))
        assert code == 1
        assert "no palette" in err

    def test_unknown_palette(self, capsys, make_png, tmp_path):
        source = make_png(PIXELS, 4, 1)
        code, _text, err = run(
            capsys, "quantize", source, "--palette", "nope", "-o", str(tmp_path / "o.png")
        )
        assert code == 1
        assert "unknown palette" in err

    def test_missing_input(self, capsys, tmp_path):
        code, _text, err = run(
            capsys,
            "quantize",
            "/no/such.png",
            "--palette",
            "pico8",
            "-o",
            str(tmp_path / "out.png"),
        )
        assert code == 1
        assert "could not read" in err

    def test_bad_swatch_extension(self, capsys, make_png, tmp_path):
        source = make_png(PIXELS, 4, 1)
        code, _text, err = run(
            capsys,
            "quantize",
            source,
            "--palette",
            "pico8",
            "-o",
            str(tmp_path / "out.png"),
            "--swatch-out",
            str(tmp_path / "s.gif"),
        )
        assert code == 1
        assert "swatch-out" in err

    def test_missing_out_argument(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["quantize", "a.png", "--palette", "pico8"])
        assert excinfo.value.code == 1

    def test_palette_and_colors_conflict(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["quantize", "a.png", "--palette", "pico8", "--colors", "4", "-o", "x.png"])
        assert excinfo.value.code == 1

    def test_bad_dither_argument(self):
        with pytest.raises(SystemExit) as excinfo:
            main(["quantize", "a.png", "--palette", "pico8", "--dither", "noise", "-o", "x.png"])
        assert excinfo.value.code == 1


class TestVersion:
    def test_version(self, capsys):
        with pytest.raises(SystemExit) as excinfo:
            main(["--version"])
        assert excinfo.value.code == 0
        assert "palette-quant %s" % __version__ in capsys.readouterr().out
