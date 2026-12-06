# palette-quant

**Turn any PNG into a crisp retro-palette PNG — no dependencies, no ImageMagick, no Pillow.**

`palette-quant` quantizes images to a fixed palette (PICO-8, Game Boy, Endesga-32, your own
`.gpl`/`.hex`, or N colours extracted from the image itself) and dithers with ordered Bayer or
Floyd–Steinberg. Pure Python standard library: `zlib` and `struct` do the PNG work, so the tool
runs anywhere Python 3.9 runs — CI, a game-jam laptop, a build script. Colours can be matched in
sRGB or in perceptually uniform **OKLab** (`--metric oklab`), and every PNG chunk CRC32 is
checked on read, so a damaged file fails with a message instead of turning into wrong pixels.

| Original | Endesga-32, Floyd–Steinberg |
| --- | --- |
| ![original](examples/demo.png) | ![quantized](examples/demo-32.png) |

```console
$ palette-quant inspect examples/demo.png --palette pico8
160x120 8-bit rgba
  file        4.6 KB (4700 bytes)
  colours     227 unique RGB, 227 unique RGBA
  alpha       fully opaque

palette fit (16 colours)
  exact       0 px (0.0%) are exactly a palette colour
  outside     227 unique colours need mapping
  distance    mean 37.7, max 60.5 (RGB euclidean) worst #ffc46e
  used        5 of 16 colours

palette usage
  5  #5f574f  8785 px  45.8%
  1  #1d2b53  6643 px  34.6%
  4  #ab5236  2468 px  12.9%
  15  #ffccaa  797 px  4.2%
  7  #fff1e8  507 px  2.6%

top colours
  #60442e  1200 px  6.2%
  #543a28  1200 px  6.2%
  #ffe478  529 px  2.8%
  #f6eee4  451 px  2.3%
  #ffc46e  268 px  1.4%
  #214029  183 px  1.0%
  #1f3d28  178 px  0.9%
  #1d3a26  177 px  0.9%

$ palette-quant quantize examples/demo.png --palette endesga32 --dither floyd \
      --out examples/demo-32.png
examples/demo.png -> examples/demo-32.png  160x120, 32 colours, floyd, exact 0.0%, 5.9 KB
```

That first report is the point: PICO-8 can only reach **5 of its 16 colours** on this sunset, so
the result will band. `--colors 16` shows the image needs a palette with more blues and purples
(`used 15 of 16`, mean distance 6.7). Pick a palette that fits before you blame the dithering.

## Install

```bash
pip install git+https://github.com/Gamttae/palette-quant.git
```

Or from a checkout: `python -m palette_quant …`. PNG in, PNG out.

## Quick start

```bash
# a built-in palette
palette-quant quantize sprite.png --palette pico8 --out sprite-pico.png

# 4-colour Game Boy look, no dithering
palette-quant quantize sprite.png --palette gameboy --dither none --out sprite-gb.png

# let median cut pick 16 colours from the image, then Bayer-dither
palette-quant quantize photo.png --colors 16 --dither bayer4 --out photo-16.png

# your own palette
palette-quant quantize sprite.png --palette-file brand.gpl --out sprite-brand.png
palette-quant quantize sprite.png --palette "#1a1c2c,#ef7d57,#ffcd75,#a7f070" --out sprite.png

# a whole folder (shell glob) into an output directory
palette-quant quantize sprites/*.png --palette gameboy --out build/sprites/

# 8-bit indexed PNG instead of RGBA, and a palette sheet
palette-quant quantize sprite.png --palette pico8 --format indexed \
      --out sprite-indexed.png --swatch-out pico8.png

# perceptual colour matching (dark blues, purples and greens land closer to how they look)
palette-quant quantize sprite.png --palette pico8 --metric oklab --out sprite-oklab.png
```

Single image: `--out` ending in `.png` is the output file. Anything else is treated as a
directory and the file is written as the input name plus `-quant.png`. With several images,
`--out` must be a directory; it is created if needed.

## Built-in palettes

| Name | Colours | Notes |
| --- | --- | --- |
| `pico8` | 16 | PICO-8 fantasy console |
| `gameboy` | 4 | DMG green |
| `sweetie16` | 16 | Sweetie 16 |
| `dawnbringer16` | 16 | DawnBringer 16 |
| `endesga32` | 32 | Endesga 32 |
| `cga16` | 16 | IBM CGA |

Aliases: `pico-8`, `dmg`, `gb`, `db16`, `sweetie`, `endesga`. `palette-quant palettes` prints every
colour; `--json` gives the same as JSON for scripts.

## Palette files

- **`.gpl`** — GIMP/Aseprite palettes: `GIMP Palette`, optional `Name:`/`Columns:`, then
  `R G B name` lines.
- **`.hex`** — one `#RRGGBB` per line (3-digit `#f0a` works too), bare `RRGGBB`, or a
  comma/space separated list. `;` and `//` start comments.

Duplicates are dropped, order is kept, and more than 256 colours is an error (an 8-bit PNG
cannot index them).

## Colour metrics

`--metric` decides what "nearest colour" means.

| `--metric` | Distance | Notes |
| --- | --- | --- |
| `rgb` (default) | plain squared sRGB distance | fastest, matches the numbers in the file; what most pixel tools do |
| `weighted` | sRGB with channel weights 2/4/3 (R/G/B) | a cheap nod to green's weight in perceived brightness |
| `oklab` | Euclidean distance in OKLab | perceptually uniform; costs a `cbrt`-based conversion per new colour |

OKLab (2020) converts each 8-bit sRGB colour with the standard pipeline: sRGB →
linear sRGB → LMS → cube root → Lab, so distance tracks how different two colours *look*. It
matters most in the dark end, where sRGB distance lies: with the palette `#000000` + `#141414`, a
very dark blue `#00001c` is nearer to black in raw sRGB numbers (28² = 784 vs 864), but OKLab
picks the dark grey, because the blue's lightness sits much closer to 20 than to 0.

Dithering still diffuses the error in sRGB — the choice of palette entry is what changes. Palette
conversions are cached per unique colour, so the cost is close to the `rgb` metric on flat art.

## Dithering

| Mode | What it does | Use it for |
| --- | --- | --- |
| `none` | nearest palette colour | flat art, UI, clean pixel sprites |
| `bayer4` | 4×4 ordered Bayer | the classic pixel-art texture; the default choice for photos |
| `bayer8` | 8×8 ordered Bayer | finer, less visible grid than 4×4 |
| `floyd` | Floyd–Steinberg error diffusion | smooth gradients; more organic, can look noisy in flat areas |

`--dither-strength` (0–255, default 32) scales the ordered offset or the diffused error. `0`
makes Bayer identical to `none`; higher values trade banding for texture. Floyd is serpentine by
default (error snakes left/right by row) — `--no-serpentine` gives the plain left-to-right pass.
Output is deterministic: same input, palette and flags, same bytes.

## Transparency

`--alpha-threshold N` (0–255, default 128) decides what counts as transparent: alpha **below** N
becomes fully transparent and is never dithered or matched. Pixels at or above it keep their
alpha in RGBA output.

- `--format rgba` (default) keeps partial alpha per pixel.
- `--format indexed` stores alpha as one entry in the palette's tRNS chunk, so alpha becomes
  binary (0 or 255). If the image has transparent pixels, one index slot is reserved for them;
  a full 256-colour palette therefore cannot hold transparency, and the tool tells you to use
  RGBA instead.

## Inspecting an image

```bash
palette-quant inspect sprite.png --palette pico8
palette-quant inspect sprite.png --colors 8 --json > report.json
```

`inspect` answers "is this palette even close?". It reports the source PNG format, unique colour
counts, transparency, the share of pixels that already match a palette colour exactly, the mean
and worst nearest-colour distance, how many palette entries are actually used, per-colour usage,
and the image's most common colours. A palette that uses 5 of 16 entries is a bad fit, no matter
how good the dither looks.

## Swatches

`--swatch-out` writes the resolved palette (including `--colors` output) as `.png` (a grid),
`.gpl`, or `.hex`. `--swatch-columns` and `--swatch-cell` control the PNG grid.

## Python API

```python
from palette_quant import png, palettes, quantize

image = png.decode_file("sprite.png")
palette = palettes.get_preset("pico8")           # or palettes.load_palette_file("x.gpl")
result = quantize.quantize(image, palette, dither="bayer4", mode="rgba")
png.write_png("out.png", png.encode_rgba(image.width, image.height, result.rgba))
```

Every module is importable and free of side effects: `png` (codec), `palettes` (presets and
parsing), `quantize` (median cut, nearest colour, dithering), `analysis`, `swatch`.

## PNG support

Read: colour types 0 (grayscale), 2 (RGB), 3 (indexed), 4 (grayscale+alpha), 6 (RGBA); bit depths
1/2/4/8/16; all five filter types; Adam7 interlacing; `tRNS` for palette, gray and RGB; `gAMA` is
reported.

Every chunk's CRC32 is recomputed while reading and compared with the stored value. A mismatch
stops with

```console
palette-quant: error: CRC32 mismatch in 'IDAT' chunk: stored 0x1a2b3c4d, computed 0x5e6f7a8b; the file is damaged (pass --ignore-crc to decode it anyway)
```

so a truncated download, a half-written file or a bad disk shows up as an error rather than as a
pixel-art result in the wrong colours. `--ignore-crc` (on `quantize` and `inspect`) skips the
check for files you know are damaged but readable. Files this tool writes always carry correct
CRCs.

Write: 8-bit RGBA (colour type 6) and 8-bit indexed (colour type 3, with `tRNS` when the palette
carries alpha).

## Caveats and limits

- **PNG only.** JPEG, GIF, WebP and APNG are not read. Convert first.
- **Only three distance metrics.** `rgb`, `weighted` and `oklab`; no CIELAB, no CMC or
  CIE94, and no colour management (ICC). Exact palette hits are identical however you measure.
- **16-bit input is reduced to 8-bit by keeping the high byte.** Good enough for palette work,
  not a colour-managed conversion. ICC profiles and gamma are not applied.
- **Ordered dithering uses one offset for R, G and B.** Some implementations rotate the matrix
  per channel; this one does not, which keeps pixel-art output stable and predictable.
- **Floyd error does not cross transparent pixels or image edges.** Error is dropped there
  rather than smeared into the transparent region.
- **Median cut samples large images** (up to ~300,000 pixels) when `--colors` builds a palette,
  so the palette reflects the image but not every pixel of a 20-megapixel photo.
- **No k-means or palette refinement.** Median cut is fast and deterministic; it is not the
  highest-quality quantizer in existence.
- **Indexed alpha is binary**, as explained above. One tRNS value per palette entry.
- **The whole image lives in memory**, and output rows use filter type 0, so files are larger
  than a well-filtered encoder would produce. Palette PNGs are small anyway.
- **Pixel loops are pure Python.** About 1–2 s per megapixel with no dithering and 5 s or more
  with Floyd–Steinberg, depending on how many colours the image has; fine for sprites and
  screenshots, slow for a folder of large photos.
- **CRC is a corruption check, not a security boundary.** It catches damaged bytes, but a file
  can be well-formed and still not be the image you meant; `--ignore-crc` turns the check off
  deliberately.
- **Output is capped at 256 palette entries**, the 8-bit indexed limit.

## Development

```bash
python -m pytest        # 243 tests, including PNGs written by pypng and Pillow
python -m ruff check .
python examples/make_demo.py   # regenerate examples/demo*.png
```

The decoder tests use fixtures produced by independent encoders (`pypng`, Pillow) in
`tests/data/`, so they are not a round-trip of this project's own writer.

MIT licensed.
