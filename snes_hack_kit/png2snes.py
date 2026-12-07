"""Convert a PNG into SNES tiles and a palette.

    python3 -m snes_hack_kit.png2snes art.png --tiles art.bin --pal art.pal [--preview art_preview.png]
                                              [--bpp 4] [--order rows|16x16] [--no-reduce]

The image's width and height must be multiples of 8 (16 for --order 16x16). Any PNG works: indexed, RGB or RGBA.
The palette is built from the colours the image uses: colour 0 is transparent (pixels with alpha below 50%,
or an indexed PNG's transparent colour), followed by the image's colours in order of first appearance, rounded
to the SNES's 5 bits per channel. The limit is 15 colours at 4bpp and 3 at 2bpp. Over the limit, the
least-used colour closest to another is merged into it, repeatedly, and each merge is printed; --no-reduce
makes that an error instead. --preview writes an indexed PNG of the result, as the SNES will draw it.

Outputs:
  tiles:   planar SNES tiles (4bpp: 32 bytes per 8x8 tile; 2bpp: 16), in reading order, left to right and top
           to bottom. --order 16x16 instead groups each 16x16 block's four tiles together (top-left, top-right,
           bottom-left, bottom-right), which suits copying blocks one by one.
  palette: BGR555 little-endian, 2 bytes per colour, padded to 16 (4bpp) or 4 (2bpp) colours.

As a library: convert(pixels_rgba, bpp=4, reduce=True) -> Result(tiles, palette, indices, merges).
"""
import argparse, pathlib, sys
from dataclasses import dataclass, field

from . import png


def snes_colour(r, g, b):
    return (r >> 3) | (g >> 3) << 5 | (b >> 3) << 10


def rgb8(v):
    return ((v & 31) << 3, (v >> 5 & 31) << 3, (v >> 10 & 31) << 3)


def _distance(u, v):
    (r1, g1, b1), (r2, g2, b2) = rgb8(u), rgb8(v)
    return 2 * (r1 - r2) ** 2 + 4 * (g1 - g2) ** 2 + 3 * (b1 - b2) ** 2


@dataclass
class Result:
    palette: list                              # SNES colours, index 0 = transparent
    indices: list                              # rows of palette indices
    merges: list = field(default_factory=list) # (from_rgb, pixel_count, to_rgb)


class TooManyColours(Exception):
    pass


def quantize(pixels, bpp=4, reduce=True):
    """pixels: rows of (r, g, b, a). Returns a Result with a palette of at most 2**bpp colours."""
    limit = (1 << bpp) - 1
    counts = {}
    for row in pixels:
        for r, g, b, a in row:
            if a >= 128:
                v = snes_colour(r, g, b)
                counts[v] = counts.get(v, 0) + 1
    mapping = {v: v for v in counts}
    merges = []
    if len(counts) > limit and not reduce:
        raise TooManyColours(f"{len(counts)} colours after rounding to SNES colours; the limit at {bpp}bpp is "
                             f"{limit} plus transparent")
    while len(counts) > limit:
        _, u, v = min((counts[u] * _distance(u, v), u, v) for u in counts for v in counts if u != v)
        merges.append((rgb8(u), counts[u], rgb8(v)))
        counts[v] += counts.pop(u)
        for k in mapping:
            if mapping[k] == u:
                mapping[k] = v
    colours = list(counts)
    indices = [[colours.index(mapping[snes_colour(r, g, b)]) + 1 if a >= 128 else 0 for r, g, b, a in row]
               for row in pixels]
    return Result([0] + colours + [0] * (limit - len(colours)), indices, merges)


def encode_tile(indices, x0, y0, bpp=4):
    """One 8x8 tile in SNES planar format: bitplane pairs, 16 bytes per pair."""
    planes = [[0] * 8 for _ in range(bpp)]
    for y in range(8):
        for x in range(8):
            v = indices[y0 + y][x0 + x]
            for p in range(bpp):
                if v >> p & 1:
                    planes[p][y] |= 0x80 >> x
    out = bytearray()
    for p in range(0, bpp, 2):
        for y in range(8):
            out += bytes((planes[p][y], planes[p + 1][y]))
    return bytes(out)


def tile_order(width, height, order="rows"):
    """(x, y) pixel origins of the tiles, in output order."""
    if order == "rows":
        return [(tx * 8, ty * 8) for ty in range(height // 8) for tx in range(width // 8)]
    if order == "16x16":
        return [(bx * 16 + dx, by * 16 + dy) for by in range(height // 16) for bx in range(width // 16)
                for dy in (0, 8) for dx in (0, 8)]
    raise ValueError(f"unknown tile order {order!r}")


def encode_tiles(indices, bpp=4, order="rows"):
    h, w = len(indices), len(indices[0])
    return b"".join(encode_tile(indices, x, y, bpp) for x, y in tile_order(w, h, order))


def encode_palette(palette):
    return b"".join(v.to_bytes(2, "little") for v in palette)


def write_preview(path, result):
    png.write(path, len(result.indices[0]), len(result.indices), result.indices, [rgb8(v) for v in result.palette])


def main(argv=None):
    ap = argparse.ArgumentParser(prog="png2snes", description=__doc__.split("\n\n")[0])
    ap.add_argument("image")
    ap.add_argument("--tiles", required=True, help="output: SNES tile data")
    ap.add_argument("--pal", required=True, help="output: BGR555 palette")
    ap.add_argument("--preview", help="output: indexed PNG of the converted result")
    ap.add_argument("--bpp", type=int, choices=(2, 4), default=4)
    ap.add_argument("--order", choices=("rows", "16x16"), default="rows")
    ap.add_argument("--no-reduce", action="store_true", help="fail instead of merging colours over the limit")
    a = ap.parse_args(argv)
    try:
        w, h, pixels = png.read_rgba(a.image)
    except (OSError, png.PngError) as e:
        sys.exit(f"{a.image}: {e}")
    step = 16 if a.order == "16x16" else 8
    if w % step or h % step:
        sys.exit(f"{a.image}: {w}x{h} is not a multiple of {step} in both directions")
    try:
        res = quantize(pixels, a.bpp, reduce=not a.no_reduce)
    except TooManyColours as e:
        sys.exit(f"{a.image}: {e}")
    for frm, n, to in res.merges:
        print(f"merged rgb{frm} ({n} px) -> rgb{to}")
    tiles = encode_tiles(res.indices, a.bpp, a.order)
    pathlib.Path(a.tiles).write_bytes(tiles)
    pathlib.Path(a.pal).write_bytes(encode_palette(res.palette))
    if a.preview:
        write_preview(a.preview, res)
    print(f"{a.image}: {len(tiles) // (8 * a.bpp)} tiles, {len(res.palette)} palette entries "
          f"({len(res.merges)} merges) -> {a.tiles}, {a.pal}")


if __name__ == "__main__":
    main()
