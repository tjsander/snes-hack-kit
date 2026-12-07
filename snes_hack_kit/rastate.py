"""Read SNES work RAM (WRAM, $7E:0000-$7F:FFFF) out of an emulator save state.

    python3 -m snes_hack_kit.rastate STATE --sig 1F9A=20 [--sig 1F99=FF] dump 1F70 48
    python3 -m snes_hack_kit.rastate STATE --sig 1F9A=20 extract wram.bin

Handles RetroArch states as saved by any SNES core: rzip-compressed ("#RZIPv"), the "RASTATE" container,
or a raw core state. Cores that keep WRAM as one raw 128 KiB block (bsnes, Snes9x, Mesen-S) all work.

A save state is mostly opaque, so WRAM is found by what you know about it: each --sig ADDR=HEX says that the
bytes HEX sit at WRAM address ADDR ($0000-$1FFFF, i.e. $7E:ADDR, or $1xxxx for $7F). Every place in the
state where all signatures match is a candidate; give enough signature bytes to make it unique (4-8 bytes of
values you can read off in a debugger usually suffice). --offset N skips the search when the offset is known.

As a library: unpack(data) -> bytes; find_wram(data, sigs) -> [offsets]; wram(data, offset) -> bytes.
"""
import argparse, pathlib, struct, sys, zlib

WRAM_SIZE = 0x20000


def unpack(data):
    """Undo RetroArch's rzip compression and RASTATE container, if present; return the core's state."""
    if data.startswith(b"#RZIPv"):
        total = struct.unpack_from("<Q", data, 12)[0]
        out, pos = bytearray(), 20
        while pos < len(data) and len(out) < total:
            n = struct.unpack_from("<I", data, pos)[0]
            out += zlib.decompress(data[pos + 4:pos + 4 + n])
            pos += 4 + n
        data = bytes(out)
    if data.startswith(b"RASTATE"):
        pos, blocks = 8, {}
        while pos + 8 <= len(data):
            tag, n = data[pos:pos + 4], struct.unpack_from("<I", data, pos + 4)[0]
            blocks[tag] = data[pos + 8:pos + 8 + n]
            pos += 8 + ((n + 7) & ~7)
            if tag == b"END ":
                break
        data = blocks.get(b"MEM ", data)
    return data


def parse_sig(text):
    """'1F9A=20FF' -> (0x1F9A, b'\\x20\\xff')"""
    addr, _, hexbytes = text.partition("=")
    a = int(addr.removeprefix("$").removeprefix("0x"), 16) & 0x1FFFF
    b = bytes.fromhex(hexbytes)
    if not b:
        raise ValueError(f"signature {text!r} has no bytes")
    return a, b


def find_wram(data, sigs):
    """Offsets in data where a 128 KiB WRAM image would match every (addr, bytes) signature."""
    if not sigs:
        raise ValueError("at least one signature is needed")
    sigs = sorted(sigs, key=lambda s: -len(s[1]))
    anchor_addr, anchor = sigs[0]
    hits, start = [], 0
    while True:
        i = data.find(anchor, start)
        if i < 0:
            return hits
        start = i + 1
        base = i - anchor_addr
        if base < 0 or base + WRAM_SIZE > len(data):
            continue
        if all(data[base + a:base + a + len(b)] == b for a, b in sigs[1:]):
            hits.append(base)


def wram(data, offset):
    return data[offset:offset + WRAM_SIZE]


def hexdump(mem, start, length):
    lines = []
    for row in range(start - start % 16, start + length, 16):
        cells = [f"{mem[a]:02X}" if start <= a < start + length else "  " for a in range(row, row + 16)]
        lines.append(f"${row:05X}: " + " ".join(cells))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="rastate", description=__doc__.split("\n\n")[0])
    ap.add_argument("state")
    ap.add_argument("--sig", action="append", default=[], metavar="ADDR=HEX",
                    help="bytes known to be at a WRAM address, e.g. 1F9A=20; repeatable")
    ap.add_argument("--offset", type=lambda s: int(s, 0), help="WRAM offset in the unpacked state, if known")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dump", help="hex-dump a WRAM range")
    d.add_argument("addr", type=lambda s: int(s.removeprefix("$"), 16))
    d.add_argument("length", type=lambda s: int(s, 0))
    e = sub.add_parser("extract", help="write all 128 KiB of WRAM to a file")
    e.add_argument("out")
    sub.add_parser("unpack", help="write the unpacked core state next to the input (.unpacked)")
    a = ap.parse_args(argv)

    data = unpack(pathlib.Path(a.state).read_bytes())
    if a.cmd == "unpack":
        out = pathlib.Path(a.state + ".unpacked")
        out.write_bytes(data)
        print(f"wrote {out} ({len(data)} bytes)")
        return
    if a.offset is not None:
        base = a.offset
    else:
        try:
            hits = find_wram(data, [parse_sig(s) for s in a.sig])
        except ValueError as err:
            sys.exit(f"rastate: {err} (use --sig ADDR=HEX, or --offset)")
        if not hits:
            sys.exit("rastate: no place in the state matches all the signatures")
        if len(hits) > 1:
            print(f"note: {len(hits)} candidates ({', '.join(hex(h) for h in hits[:5])}); using the first. "
                  f"Add --sig bytes to narrow it down.", file=sys.stderr)
        base = hits[0]
    mem = wram(data, base)
    if a.cmd == "dump":
        print(f"WRAM at offset {base:#x} in the unpacked state")
        print(hexdump(mem, a.addr & 0x1FFFF, a.length))
    else:
        pathlib.Path(a.out).write_bytes(mem)
        print(f"wrote {a.out} (WRAM from offset {base:#x})")


if __name__ == "__main__":
    main()
