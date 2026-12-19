"""WEB LAYER - the browser-side QR encoder (static/qr.js).

The permit and visitor QR codes are drawn by qr.js, so a bug there would mean a gate scanner cannot
read a driver's code. Node runs the real file; tests/web/qr_verify.py (written separately) decodes what it
produced: format bits, mask, Reed-Solomon checksums and payload, for every mask and version 1 to 10.
"""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

from tests.web.qr_verify import verify

QR_JS = Path(__file__).resolve().parents[2] / "scppms" / "web" / "static" / "qr.js"

SCRIPT = """
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8').replace('return { matrix, svg };',
  'return { matrix, svg, build: (t, m) => { const b = utf8(t); let v = 1; while (b.length + (v < 10 ? 2 : 3) > dataCapacity(v)) v++;'
  + ' return build(interleave(codewords(b, v), v), v, m); } };') + '\\nmodule.exports = QR;';
const QR = new (require('module'))(); QR._compile(src, 'qr_under_test.js');
const out = [];
const texts = JSON.parse(process.argv[2]);
for (const t of texts) { out.push([t, QR.exports.matrix(t)]); for (let m = 0; m < 8; m++) out.push([t, QR.exports.build(t, m)]); }
process.stdout.write(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class QrEncoderTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        sample = lambda n: "".join("abcdef0123456789-."[(i * 7 + n * 3) % 17] for i in range(n))
        cls.texts = [sample(n) for n in (1, 10, 26, 27, 28, 46, 47, 62, 64, 78, 95, 106, 122, 140, 154, 178, 213)]
        cls.texts += ["a3f1c2d4-5b6e-4f70-8a9b-0c1d2e3f4a5b.59923841.dcde83c15e58f143", "قف عند البوابة", "x" * 213]
        r = subprocess.run(["node", "-e", SCRIPT, str(QR_JS), json.dumps(cls.texts, ensure_ascii=False)],
                           capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr
        cls.symbols = json.loads(r.stdout)

    def test_every_symbol_decodes_back_to_its_text(self):
        for text, matrix in self.symbols:
            with self.subTest(text=text[:20], version=(len(matrix) - 17) // 4):
                self.assertEqual(text, verify(matrix))

    def test_all_versions_from_1_to_10_are_exercised(self):
        versions = {(len(m) - 17) // 4 for _, m in self.symbols}
        self.assertEqual(set(range(1, 11)), versions)

    def test_a_permit_token_fits_without_a_huge_symbol(self):
        token = "a3f1c2d4-5b6e-4f70-8a9b-0c1d2e3f4a5b.59923841.dcde83c15e58f143"          # what the server issues
        size = len(next(m for t, m in self.symbols if t == token))
        self.assertLessEqual((size - 17) // 4, 6)                                       # small enough for a phone to scan from a car

    def test_corrupting_one_module_in_the_data_area_is_caught_by_the_checker(self):
        text, matrix = self.symbols[0]
        big = next(m for t, m in self.symbols if len(t) == 154)
        bad = [row[:] for row in big]; bad[-1][-1] ^= 1; bad[-2][-1] ^= 1; bad[-3][-1] ^= 1     # hits data+ec codewords
        with self.assertRaises(AssertionError):
            verify(bad)


if __name__ == "__main__":
    unittest.main()
