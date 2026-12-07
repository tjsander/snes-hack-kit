import pathlib, tempfile, unittest
from snes_hack_kit import png, png2snes


class Png2SnesTest(unittest.TestCase):
    def test_tile_encoding_4bpp(self):
        # one tile: row y uses colour y (0-7) everywhere
        idx = [[y] * 8 for y in range(8)]
        t = png2snes.encode_tile(idx, 0, 0, 4)
        self.assertEqual(len(t), 32)
        for y in range(8):
            self.assertEqual(t[2 * y], 0xFF if y & 1 else 0)          # plane 0
            self.assertEqual(t[2 * y + 1], 0xFF if y & 2 else 0)      # plane 1
            self.assertEqual(t[16 + 2 * y], 0xFF if y & 4 else 0)     # plane 2
            self.assertEqual(t[16 + 2 * y + 1], 0)                    # plane 3

    def test_tile_encoding_2bpp_and_pixel_order(self):
        idx = [[3, 0, 0, 0, 0, 0, 0, 1]] + [[0] * 8 for _ in range(7)]
        t = png2snes.encode_tile(idx, 0, 0, 2)
        self.assertEqual(len(t), 16)
        self.assertEqual(t[0], 0b10000001)
        self.assertEqual(t[1], 0b10000000)

    def test_tile_orders(self):
        self.assertEqual(png2snes.tile_order(16, 16, "rows"), [(0, 0), (8, 0), (0, 8), (8, 8)])
        self.assertEqual(png2snes.tile_order(32, 16, "16x16")[:5], [(0, 0), (8, 0), (0, 8), (8, 8), (16, 0)])

    def test_palette_and_transparency(self):
        red, blue, clear = (248, 0, 0, 255), (0, 0, 248, 255), (10, 20, 30, 0)
        res = png2snes.quantize([[clear, red, blue, red]])
        self.assertEqual(res.indices, [[0, 1, 2, 1]])
        self.assertEqual(res.palette[:3], [0, 0x001F, 0x7C00])
        self.assertEqual(len(res.palette), 16)

    def test_reduction_merges_least_used_close_colour(self):
        row = [(8 * i, 0, 0, 255) for i in range(17)] + [(0, 0, 0, 255)] * 10
        res = png2snes.quantize([row])
        self.assertEqual(len(res.palette), 16)
        self.assertEqual(len(res.merges), 2)
        with self.assertRaises(png2snes.TooManyColours):
            png2snes.quantize([row], reduce=False)

    def test_png_round_trip_and_cli(self):
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            pixels = [[(x + y) % 4 for x in range(16)] for y in range(8)]
            pal = [(0, 0, 0), (248, 0, 0), (0, 248, 0), (0, 0, 248)]
            png.write(d / "in.png", 16, 8, pixels, pal)
            w, h, px, p2 = png.read(d / "in.png")
            self.assertEqual((w, h, px), (16, 8, pixels))
            self.assertEqual(p2, pal)
            w, h, rgba = png.read_rgba(d / "in.png")
            self.assertEqual(rgba[0][1], (248, 0, 0, 255))
            self.assertEqual(rgba[0][0][3], 0)                       # index 0 is transparent (tRNS)
            png2snes.main([str(d / "in.png"), "--tiles", str(d / "t.bin"), "--pal", str(d / "p.pal"),
                           "--preview", str(d / "prev.png")])
            self.assertEqual(len((d / "t.bin").read_bytes()), 2 * 32)
            self.assertEqual(len((d / "p.pal").read_bytes()), 32)
            self.assertEqual(png.read(d / "prev.png")[2], pixels)


if __name__ == "__main__":
    unittest.main()
