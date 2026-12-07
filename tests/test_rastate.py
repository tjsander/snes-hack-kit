import struct, unittest, zlib
from snes_hack_kit import rastate


def make_wram():
    w = bytearray(rastate.WRAM_SIZE)
    w[0x1F99:0x1F9D] = b"\xff\x20\x04\xff"
    w[0x0BAD:0x0BAF] = b"\x80\x02"
    return bytes(w)


def rastate_container(core_state):
    def block(tag, body):
        return tag + struct.pack("<I", len(body)) + body + b"\0" * (-len(body) % 8)
    return b"RASTATE\x01" + block(b"MEM ", core_state) + block(b"END ", b"")


def rzip(data, chunk=0x8000):
    out = b"#RZIPv\x01#" + struct.pack("<I", chunk) + struct.pack("<Q", len(data))
    for i in range(0, len(data), chunk):
        c = zlib.compress(data[i:i + chunk])
        out += struct.pack("<I", len(c)) + c
    return out


class RastateTest(unittest.TestCase):
    def setUp(self):
        self.core = b"HEADER" * 50 + make_wram() + b"TRAILER" * 10

    def test_unpack_layers(self):
        self.assertEqual(rastate.unpack(self.core), self.core)
        self.assertEqual(rastate.unpack(rastate_container(self.core)), self.core)
        self.assertEqual(rastate.unpack(rzip(rastate_container(self.core))), self.core)

    def test_find_and_read(self):
        hits = rastate.find_wram(self.core, [rastate.parse_sig("1F99=FF2004FF"), rastate.parse_sig("$0BAD=8002")])
        self.assertEqual(hits, [300])
        mem = rastate.wram(self.core, hits[0])
        self.assertEqual(mem[0x0BAD], 0x80)

    def test_signature_must_match_everywhere(self):
        self.assertEqual(rastate.find_wram(self.core, [rastate.parse_sig("1F99=FF2004FF"),
                                                       rastate.parse_sig("0BAD=FFFF")]), [])

    def test_parse_sig_7f_bank(self):
        self.assertEqual(rastate.parse_sig("7FFF90=01"), (0x1FF90, b"\x01"))


if __name__ == "__main__":
    unittest.main()
