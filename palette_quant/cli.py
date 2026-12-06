"""Command line interface for palette-quant."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import List, Optional, Sequence

from . import __version__
from .analysis import analyze_image, format_bytes, hex_color, render_analysis
from .errors import PaletteQuantError
from .palettes import (
    PRESETS,
    get_preset,
    preset_names,
    resolve_palette,
    validate_palette,
)
from .png import PNGImage, decode_file, encode_indexed, encode_rgba, write_png
from .quantize import DITHER_MODES, METRICS, palette_from_image, quantize
from .swatch import write_swatch

EXIT_OK = 0
EXIT_ERROR = 1


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        self.print_usage(sys.stderr)
        self.exit(EXIT_ERROR, "%s: error: %s\n" % (self.prog, message))


def _add_palette_options(parser: argparse.ArgumentParser) -> None:
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--palette",
        metavar="NAME",
        help="built-in name (%s), hex list (#ff004d,#00e436) or a palette file"
        % ", ".join(preset_names()),
    )
    group.add_argument("--palette-file", metavar="PATH", help=".gpl / .hex palette file")
    group.add_argument(
        "--colors", type=int, metavar="N", help="extract an N-colour palette with median cut"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="palette-quant",
        description=(
            "Quantize PNG images to a retro palette with ordered or Floyd-Steinberg "
            "dithering. Standard library only."
        ),
    )
    parser.add_argument("--version", action="version", version="palette-quant %s" % __version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    quantize_parser = subparsers.add_parser("quantize", help="map one or more PNGs onto a palette")
    quantize_parser.add_argument("images", nargs="+", help="input PNG files")
    quantize_parser.add_argument(
        "-o",
        "--out",
        required=True,
        metavar="PATH",
        help="output .png file (single image) or output directory (batch)",
    )
    _add_palette_options(quantize_parser)
    quantize_parser.add_argument(
        "--dither",
        choices=list(DITHER_MODES),
        default="none",
        help="dither mode (default: none)",
    )
    quantize_parser.add_argument(
        "--dither-strength",
        type=int,
        default=32,
        metavar="N",
        help="ordered dither amplitude / Floyd error scale, 0-255 (default: 32)",
    )
    quantize_parser.add_argument(
        "--no-serpentine",
        dest="serpentine",
        action="store_false",
        help="use plain left-to-right Floyd-Steinberg instead of serpentine",
    )
    quantize_parser.set_defaults(serpentine=True)
    quantize_parser.add_argument(
        "--alpha-threshold",
        type=int,
        default=128,
        metavar="N",
        help="pixels with alpha below N become transparent, 0-255 (default: 128)",
    )
    quantize_parser.add_argument(
        "--format",
        choices=["rgba", "indexed"],
        default="rgba",
        help="output PNG flavour (default: rgba, which keeps partial alpha)",
    )
    quantize_parser.add_argument(
        "--metric",
        choices=list(METRICS),
        default="rgb",
        help="colour distance for nearest-colour matching: rgb, weighted, or oklab "
        "(perceptual; default: rgb)",
    )
    quantize_parser.add_argument(
        "--ignore-crc",
        action="store_true",
        help="decode damaged PNGs without checking chunk CRC32 values",
    )
    quantize_parser.add_argument(
        "--swatch-out", metavar="PATH", help="also export the palette as .png, .gpl or .hex"
    )
    quantize_parser.add_argument("--swatch-columns", type=int, default=8, metavar="N")
    quantize_parser.add_argument("--swatch-cell", type=int, default=24, metavar="PX")
    quantize_parser.add_argument("-q", "--quiet", action="store_true", help="no per-file output")

    inspect_parser = subparsers.add_parser(
        "inspect", help="show unique colours and how well a palette fits"
    )
    inspect_parser.add_argument("image", help="input PNG file")
    _add_palette_options(inspect_parser)
    inspect_parser.add_argument(
        "--alpha-threshold", type=int, default=128, metavar="N", help="alpha cutoff (default: 128)"
    )
    inspect_parser.add_argument("--top", type=int, default=8, metavar="N", help="rows to show")
    inspect_parser.add_argument(
        "--ignore-crc",
        action="store_true",
        help="decode damaged PNGs without checking chunk CRC32 values",
    )
    inspect_parser.add_argument("--json", action="store_true", help="print JSON")

    palettes_parser = subparsers.add_parser("palettes", help="list built-in palettes")
    palettes_parser.add_argument("--json", action="store_true", help="print JSON")
    return parser


def _load_palette(args: argparse.Namespace, image: Optional[PNGImage]) -> List:
    if args.colors is not None:
        if image is None:
            raise PaletteQuantError("--colors needs an image to extract colours from")
        return palette_from_image(image, args.colors, args.alpha_threshold)
    return resolve_palette(args.palette, args.palette_file)


def _target_path(out: str, image_path: str, multiple: bool) -> str:
    if multiple or not out.lower().endswith(".png"):
        os.makedirs(out, exist_ok=True)
        stem = os.path.splitext(os.path.basename(image_path))[0]
        return os.path.join(out, stem + "-quant.png")
    parent = os.path.dirname(os.path.abspath(out))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    return out


def _run_quantize(args: argparse.Namespace) -> int:
    images = []
    for path in args.images:
        images.append((path, decode_file(path, verify_crc=not args.ignore_crc)))
    first = images[0][1]
    palette = validate_palette(_load_palette(args, first))

    if args.swatch_out:
        write_swatch(args.swatch_out, palette, args.swatch_columns, args.swatch_cell)
        if not args.quiet:
            print("palette swatch -> %s (%d colours)" % (args.swatch_out, len(palette)))

    multiple = len(images) > 1
    for path, image in images:
        target = _target_path(args.out, path, multiple)
        result = quantize(
            image,
            palette,
            dither=args.dither,
            strength=args.dither_strength,
            alpha_threshold=args.alpha_threshold,
            metric=args.metric,
            serpentine=args.serpentine,
            mode=args.format,
        )
        if args.format == "indexed":
            if result.output_palette is None:
                raise PaletteQuantError("indexed output has no palette")
            data = encode_indexed(
                image.width, image.height, result.indices or b"", result.output_palette
            )
        else:
            data = encode_rgba(image.width, image.height, result.rgba)
        write_png(target, data)

        if not args.quiet:
            pixels = result.opaque_pixels or 1
            exact = result.exact_pixels / pixels * 100.0
            extra = ""
            if result.transparent_pixels:
                extra = ", %d transparent px" % result.transparent_pixels
            print(
                "%s -> %s  %dx%d, %d colours, %s, exact %.1f%%%s, %s"
                % (
                    path,
                    target,
                    image.width,
                    image.height,
                    len(palette),
                    args.dither,
                    exact,
                    extra,
                    format_bytes(len(data)),
                )
            )
    return EXIT_OK


def _run_inspect(args: argparse.Namespace) -> int:
    image = decode_file(args.image, verify_crc=not args.ignore_crc)
    palette = None
    if args.palette or args.palette_file or args.colors is not None:
        palette = validate_palette(_load_palette(args, image))
    report = analyze_image(
        image, palette=palette, alpha_threshold=args.alpha_threshold, top=args.top
    )
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(render_analysis(report, top=args.top))
    return EXIT_OK


def _run_palettes(args: argparse.Namespace) -> int:
    if args.json:
        print(json.dumps(PRESETS, indent=2))
        return EXIT_OK
    for name in preset_names():
        colors = get_preset(name)
        print("%-14s %2d  %s" % (name, len(colors), " ".join(hex_color(c) for c in colors)))
    return EXIT_OK


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        if args.command == "quantize":
            return _run_quantize(args)
        if args.command == "inspect":
            return _run_inspect(args)
        return _run_palettes(args)
    except PaletteQuantError as exc:
        print("palette-quant: error: %s" % exc, file=sys.stderr)
        return EXIT_ERROR
    except OSError as exc:
        print("palette-quant: error: %s" % exc, file=sys.stderr)
        return EXIT_ERROR


def cli() -> None:
    sys.exit(main())


if __name__ == "__main__":  # pragma: no cover
    cli()
