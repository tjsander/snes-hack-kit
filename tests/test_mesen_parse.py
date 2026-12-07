import unittest
from snes_hack_kit import mesen


class ParseTest(unittest.TestCase):
    def test_parse(self):
        out = "\n".join(["MODE 02", "PNG title 89504e47", "DUMP oam 0102ff", "Uninitialized memory read",
                         "MODE 04", "HARNESS done"])
        r = mesen.parse(out)
        self.assertTrue(r.ok)
        self.assertEqual(r.get("MODE"), ["02", "04"])
        self.assertEqual(r.screenshots["title"], b"\x89PNG")
        self.assertEqual(r.dumps["oam"], b"\x01\x02\xff")
        self.assertNotIn("Uninitialized memory read", r.lines)

    def test_status(self):
        self.assertEqual(mesen.parse("HARNESS error boom at x").error, "boom at x")
        self.assertEqual(mesen.parse("no harness line").status, "crash")

    def test_params_are_quoted(self):
        s = mesen.build_script("", {"A": 'say "hi"\\n'})
        self.assertIn('["A"] = "say \\"hi\\"\\\\n"', s)


if __name__ == "__main__":
    unittest.main()
