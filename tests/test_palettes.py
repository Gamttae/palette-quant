import os

import pytest

from palette_quant.errors import PaletteError
from palette_quant.palettes import (
    PRESETS,
    get_preset,
    load_palette_file,
    parse_gpl,
    parse_hex,
    parse_hex_line,
    preset_names,
    resolve_palette,
    to_gpl,
    to_hex_text,
    validate_palette,
)


class TestPresets:
    def test_known_sizes(self):
        assert len(get_preset("pico8")) == 16
        assert len(get_preset("gameboy")) == 4
        assert len(get_preset("endesga32")) == 32
        assert len(get_preset("sweetie16")) == 16

    def test_all_presets_are_unique_and_in_range(self):
        for name, colors in PRESETS.items():
            assert len(colors) == len(set(colors)), name
            assert all(0 <= value <= 255 for color in colors for value in color), name
            assert 1 <= len(colors) <= 256

    def test_case_insensitive(self):
        assert get_preset("PICO8") == get_preset("pico8")

    def test_aliases(self):
        assert get_preset("pico-8") == get_preset("pico8")
        assert get_preset("dmg") == get_preset("gameboy")
        assert get_preset("endesga") == get_preset("endesga32")

    def test_unknown(self):
        with pytest.raises(PaletteError, match="unknown palette"):
            get_preset("nope")

    def test_returns_a_copy(self):
        colors = get_preset("pico8")
        colors.append((1, 2, 3))
        assert len(get_preset("pico8")) == 16

    def test_names_sorted(self):
        names = preset_names()
        assert names == sorted(names)


class TestHex:
    def test_parse_line(self):
        assert parse_hex_line("#ff004d") == (255, 0, 77)
        assert parse_hex_line("00e436") == (0, 228, 54)
        assert parse_hex_line("f0a") == (255, 0, 170)

    def test_parse_line_rejects_bad_values(self):
        with pytest.raises(PaletteError, match="RRGGBB"):
            parse_hex_line("#ff00")
        with pytest.raises(PaletteError, match="RRGGBB"):
            parse_hex_line("#gg0000")

    def test_parse_line_ignores_comments_and_blank(self):
        assert parse_hex_line("; a comment") is None
        assert parse_hex_line("   ") is None

    def test_parse_multiline(self):
        colors = parse_hex("#ff0000\n#00ff00\n")
        assert colors == [(255, 0, 0), (0, 255, 0)]

    def test_parse_comma_separated(self):
        assert parse_hex("#ff0000,#00ff00") == [(255, 0, 0), (0, 255, 0)]

    def test_parse_space_separated(self):
        assert parse_hex("#ff0000 #00ff00") == [(255, 0, 0), (0, 255, 0)]

    def test_parse_with_comments(self):
        colors = parse_hex("#ff0000 ; red\n#00ff00 // green\n")
        assert colors == [(255, 0, 0), (0, 255, 0)]

    def test_parse_empty(self):
        with pytest.raises(PaletteError, match="no colours"):
            parse_hex("\n; nothing\n")

    def test_parse_garbage(self):
        with pytest.raises(PaletteError, match="RRGGBB"):
            parse_hex("hello")

    def test_to_hex_text(self):
        assert to_hex_text([(255, 0, 77)]) == "#ff004d\n"


class TestGpl:
    GPL = """GIMP Palette
Name: Test
Columns: 4
#
  0   0   0\tblack
255   0  77\tred
  0 228  54\tgreen
"""

    def test_parse(self):
        assert parse_gpl(self.GPL) == [(0, 0, 0), (255, 0, 77), (0, 228, 54)]

    def test_without_header(self):
        assert parse_gpl("1 2 3\n4 5 6\n") == [(1, 2, 3), (4, 5, 6)]

    def test_blank_lines(self):
        assert parse_gpl("\n\n1 2 3\n\n") == [(1, 2, 3)]

    def test_short_line(self):
        with pytest.raises(PaletteError, match="not 'R G B'"):
            parse_gpl("1 2\n")

    def test_non_numeric(self):
        with pytest.raises(PaletteError, match="not 'R G B'"):
            parse_gpl("1 2 x\n")

    def test_out_of_range(self):
        with pytest.raises(PaletteError, match="outside 0-255"):
            parse_gpl("300 0 0\n")

    def test_empty(self):
        with pytest.raises(PaletteError, match="no colours"):
            parse_gpl("GIMP Palette\n#\n")

    def test_to_gpl_roundtrip(self):
        colors = [(0, 0, 0), (255, 128, 64)]
        assert parse_gpl(to_gpl(colors)) == colors


class TestFiles:
    def test_load_hex_file(self, tmp_path):
        path = os.path.join(str(tmp_path), "colors.hex")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("#112233\n#445566\n")
        assert load_palette_file(path) == [(0x11, 0x22, 0x33), (0x44, 0x55, 0x66)]

    def test_load_gpl_file(self, tmp_path):
        path = os.path.join(str(tmp_path), "colors.gpl")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("GIMP Palette\nName: x\n1 2 3\n")
        assert load_palette_file(path) == [(1, 2, 3)]

    def test_sniff_gpl_without_extension(self, tmp_path):
        path = os.path.join(str(tmp_path), "colors.data")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("GIMP Palette\nName: x\n1 2 3\n")
        assert load_palette_file(path) == [(1, 2, 3)]

    def test_missing_file(self):
        with pytest.raises(PaletteError, match="could not read"):
            load_palette_file("/no/such/palette.gpl")

    def test_empty_file(self, tmp_path):
        path = os.path.join(str(tmp_path), "empty.hex")
        open(path, "w").close()
        with pytest.raises(PaletteError, match="is empty"):
            load_palette_file(path)


class TestValidate:
    def test_dedupes_in_order(self):
        assert validate_palette([(1, 2, 3), (4, 5, 6), (1, 2, 3)]) == [(1, 2, 3), (4, 5, 6)]

    def test_rejects_empty(self):
        with pytest.raises(PaletteError, match="empty"):
            validate_palette([])

    def test_rejects_out_of_range(self):
        with pytest.raises(PaletteError, match="between 0 and 255"):
            validate_palette([(0, 0, 256)])

    def test_rejects_wrong_tuple_size(self):
        with pytest.raises(PaletteError, match="triples"):
            validate_palette([(1, 2)])

    def test_rejects_more_than_256(self):
        with pytest.raises(PaletteError, match="more than"):
            validate_palette([(i % 256, i // 256, 7) for i in range(300)])

    def test_accepts_exactly_256(self):
        assert len(validate_palette([(i, i, i) for i in range(256)])) == 256

    def test_accepts_sequences(self):
        assert validate_palette([[1, 2, 3]]) == [(1, 2, 3)]


class TestResolve:
    def test_preset(self):
        assert resolve_palette("gameboy") == get_preset("gameboy")

    def test_alias(self):
        assert resolve_palette("pico-8") == get_preset("pico8")

    def test_inline_hex(self):
        assert resolve_palette("#ff0000,#00ff00") == [(255, 0, 0), (0, 255, 0)]

    def test_file_path(self, tmp_path):
        path = os.path.join(str(tmp_path), "p.hex")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("#010203\n")
        assert resolve_palette(path) == [(1, 2, 3)]

    def test_palette_file_argument(self, tmp_path):
        path = os.path.join(str(tmp_path), "p.gpl")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("GIMP Palette\n1 2 3\n")
        assert resolve_palette(None, path) == [(1, 2, 3)]

    def test_none_is_an_error(self):
        with pytest.raises(PaletteError, match="no palette"):
            resolve_palette()

    def test_empty_is_an_error(self):
        with pytest.raises(PaletteError, match="empty"):
            resolve_palette("   ")

    def test_unknown_name(self):
        with pytest.raises(PaletteError, match="unknown palette"):
            resolve_palette("my-palette")

    def test_bare_hex_without_hash(self):
        assert resolve_palette("ff0000,00ff00") == [(255, 0, 0), (0, 255, 0)]
