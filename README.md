# snes-hack-kit

Three small tools for SNES romhacking, in Python with no dependencies beyond the standard library:

| Tool | What it does |
|---|---|
| `png2snes` | Converts a PNG into SNES tiles and a palette, reducing colours automatically and writing a preview of the result |
| `rastate` | Reads work RAM (WRAM) out of a RetroArch save state, so you can dump addresses from a moment in play |
| `mesen` | Runs a Lua test script against a ROM in headless Mesen 2 and collects its results, screenshots and memory dumps |

They came out of a Mega Man X practice hack, where they were used to build stage-select art, turn save states into spawn points, and run an automated test suite on every build.

Requires Python 3.10 or later. Run each tool as a module from the repository folder, or put the folder on `PYTHONPATH`.

## png2snes

```
python3 -m snes_hack_kit.png2snes art.png --tiles art.bin --pal art.pal --preview art_preview.png
```

- **Input:** any PNG (indexed, RGB or RGBA, 8 bits per channel), with width and height multiples of 8.
- **Palette:** built from the colours the image uses. Colour 0 is transparent: pixels with alpha below 50%, or an indexed PNG's transparent colour. Colours are rounded to the SNES's 5 bits per channel.
- **Colour limit:** 15 plus transparent at 4bpp (`--bpp 4`, the default), 3 plus transparent at 2bpp. Over the limit, the least-used colour closest to another is merged into it, repeatedly, and each merge is printed. `--no-reduce` makes that an error instead.
- **Outputs:** planar tile data in reading order, or grouped by 16×16 block with `--order 16x16`; a BGR555 palette; and with `--preview`, an indexed PNG showing exactly what the SNES will draw.

As a library, `quantize()` and `encode_tiles()` let you split an image into regions with their own palettes:

```python
from snes_hack_kit import png, png2snes
w, h, px = png.read_rgba("corners.png")
for c in range(3):                                  # three 48x48 panels, one palette each
    res = png2snes.quantize([row[48 * c:48 * c + 48] for row in px])
    tiles = png2snes.encode_tiles(res.indices)
    pal = png2snes.encode_palette(res.palette)
```

`snes_hack_kit.png` is a small PNG reader and writer that the converter uses. Use it to read or write indexed PNGs without Pillow.

## rastate

```
python3 -m snes_hack_kit.rastate STATE --sig 1F99=FF2004FF dump 1F70 48
python3 -m snes_hack_kit.rastate STATE --sig 1F99=FF2004FF extract wram.bin
python3 -m snes_hack_kit.rastate STATE unpack
```

- **Input:** a RetroArch state from any SNES core that keeps WRAM as one raw 128 KiB block (bsnes, Snes9x and Mesen-S do). It handles rzip compression and the `RASTATE` container.
- **Finding WRAM:** a state is mostly opaque, so you tell `rastate` a few bytes you know: `--sig ADDR=HEX` means the bytes `HEX` are at WRAM address `ADDR` (`$0000`–`$1FFFF`, where `$1xxxx` is bank `$7F`). Repeat `--sig` until the match is unique. A few bytes of values you can read in a debugger usually suffice. Once you know the offset for a core, `--offset N` skips the search.
- **Commands:** `dump ADDR LENGTH` prints a hex dump, `extract FILE` writes all of WRAM, and `unpack` writes the decompressed core state for inspection.

A typical use: play to a spot in RetroArch, save a state, and read the player's position, camera or flags from it to build level data.

## mesen (headless test harness)

```
python3 -m snes_hack_kit.mesen game.sfc test.lua [-p NAME=VALUE ...] [--shots DIR] [--dumps DIR]
```

It runs `Mesen --testrunner` with your script, after prepending `snes_hack_kit/lua/harness.lua`. That library lets a test read top to bottom:

```lua
H.run(function()
  H.press("start", 4)                                          -- hold Start 4 frames, then release
  H.wait_until(function() return H.read(0xD1) == 2 end, 3000, "game mode 2")
  H.wait(60)
  H.shot("after_start")                                        -- screenshot, saved with --shots
  H.report("MODE", "%02X", H.read(0xD2))                       -- result line "MODE 00"
  H.dump("oam", 0, 544, H.mem.oam)                             -- memory dump, saved with --dumps
end)
```

| Function | What it does |
|---|---|
| `H.read(addr, mem)`, `H.read16`, `H.write` | Memory access. `mem` defaults to work RAM; others are `H.mem.vram`, `.oam`, `.cgram`, `.cpu` (24-bit CPU addresses) |
| `H.press(buttons, frames, gap)`, `H.hold`, `H.release` | Controller 1. `buttons` like `"start"` or `"right+b"` |
| `H.wait(frames)`, `H.wait_until(cond, timeout, what)` | Waiting. A timeout fails the test with "timed out waiting for *what*" |
| `H.report(tag, fmt, ...)` | Prints a result line |
| `H.shot(tag)`, `H.dump(tag, start, length, mem)` | Screenshot and memory dump, passed back to Python |
| `H.on_exec(first, last, fn)` | Calls `fn` whenever the CPU executes code in that address range |
| `H.param(name, default)` | Values passed with `-p NAME=VALUE` |
| `H.state()` | CPU and PPU registers (`H.state()["cpu.pc"]`) |

Everything is passed back by printing, so Mesen's "Allow access to I/O and OS functions" can stay off. The run ends with `HARNESS done`, `HARNESS error <message>` (with the line number in your script), or `HARNESS timeout` once `--max-frames` (default 36000) is reached. The exit code is 0 only for `done`.

From Python, for a test suite:

```python
from snes_hack_kit import mesen
res = mesen.run("game.sfc", "tests/stage_select.lua", params={"STAGE": 3})
assert res.ok, res.error
assert res.get("MODE") == ["00"]
open("select.png", "wb").write(res.screenshots["after_start"])
```

**Setup notes:**
- Mesen is found from `--mesen`, `$MESEN` or `Mesen` on the `PATH`. The harness sets `DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1`, without which Mesen 2 aborts on some Linux systems.
- **Mesen needs a standard controller on port 1** (Settings > Input). If it's set to None, as it was on the install these tools were built with, button presses never reach the game.
- Tested with Mesen 2.1.1. In that version, memory *write* callbacks on PPU registers and VRAM didn't fire, while exec callbacks worked, so prefer `H.on_exec`.

See `examples/boot_screenshot.lua` for a game-agnostic starting point.

## Tests

```
python3 -m unittest discover -s tests -t .
```

## License

MIT. See [LICENSE](LICENSE).
