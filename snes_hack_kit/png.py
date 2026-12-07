"""Minimal PNG reader and indexed-PNG writer, standard library only (no Pillow needed).

read(path)  -> (width, height, pixels, palette): pixels is a list of rows of palette indices,
               palette a list of (r, g, b). Indexed PNGs only; bit depths 1, 2, 4 and 8, non-interlaced.
read_rgba(path) -> (width, height, pixels): rows of (r, g, b, a). Indexed (alpha from tRNS),
               RGB and RGBA PNGs at 8 bits per channel, non-interlaced.
write(path, width, height, pixels, palette): writes an 8-bit indexed PNG; palette index 0 is
               marked transparent (tRNS), as Aseprite expects for indexed sprites.
"""
import pathlib, struct, zlib

SIG = b"\x89PNG\r\n\x1a\n"


class PngError(Exception):
    pass


def _chunks(data):
    if not data.startswith(SIG):
        raise PngError("not a PNG file")
    pos = len(SIG)
    while pos + 8 <= len(data):
        n, tag = struct.unpack_from(">I4s", data, pos)
        yield tag, data[pos + 8:pos + 8 + n]
        pos += 12 + n
        if tag == b"IEND":
            break


def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    return a if pa <= pb and pa <= pc else (b if pb <= pc else c)


def _decode(path):
    ihdr, plte, trns, idat = None, b"", b"", bytearray()
    for tag, body in _chunks(pathlib.Path(path).read_bytes()):
        if tag == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", body)
        elif tag == b"PLTE":
            plte = body
        elif tag == b"tRNS":
            trns = body
        elif tag == b"IDAT":
            idat += body
    if ihdr is None:
        raise PngError("no IHDR chunk")
    w, h, depth, ctype, _, _, interlace = ihdr
    if interlace:
        raise PngError("interlaced PNGs aren't supported: save without interlacing")
    channels = {3: 1, 2: 3, 6: 4}.get(ctype)
    if channels is None or (ctype != 3 and depth != 8):
        raise PngError("unsupported PNG type: save it as indexed, RGB or RGBA with 8 bits per channel")
    bpp = max(1, channels * depth // 8)                 # bytes per pixel, for the filters
    stride = (w * channels * depth + 7) // 8
    raw = zlib.decompress(bytes(idat))
    lines, prev, pos = [], bytearray(stride), 0
    for _ in range(h):
        f, line = raw[pos], bytearray(raw[pos + 1:pos + 1 + stride])
        pos += 1 + stride
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b, c = prev[i], (prev[i - bpp] if i >= bpp else 0)
            line[i] = (line[i] + (0, a, b, (a + b) // 2, _paeth(a, b, c))[f]) & 0xFF
        lines.append(line)
        prev = line
    return w, h, depth, ctype, plte, trns, lines


def _indices(w, depth, line):
    if depth == 8:
        return list(line[:w])
    per, mask = 8 // depth, (1 << depth) - 1
    return [line[x // per] >> (8 - depth * (x % per + 1)) & mask for x in range(w)]


def read(path):
    w, h, depth, ctype, plte, _, lines = _decode(path)
    if ctype != 3:
        raise PngError("the PNG is not indexed colour")
    palette = [tuple(plte[i:i + 3]) for i in range(0, len(plte) - 2, 3)]
    return w, h, [_indices(w, depth, l) for l in lines], palette


def read_rgba(path):
    w, h, depth, ctype, plte, trns, lines = _decode(path)
    if ctype == 3:
        pal = [tuple(plte[i:i + 3]) + (trns[i // 3] if i // 3 < len(trns) else 255,)
               for i in range(0, len(plte) - 2, 3)]
        return w, h, [[pal[i] for i in _indices(w, depth, l)] for l in lines]
    n = 3 if ctype == 2 else 4
    return w, h, [[tuple(l[x * n:x * n + n]) + ((255,) if n == 3 else ()) for x in range(w)] for l in lines]


def write(path, w, h, pixels, palette):
    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + bytes(row) for row in pixels)
    data = (SIG + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 3, 0, 0, 0))
            + chunk(b"PLTE", b"".join(bytes(c) for c in palette))
            + chunk(b"tRNS", b"\x00")
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
    pathlib.Path(path).write_bytes(data)
