import contextlib
import io
import os
import struct
import tempfile
import unittest
import zipfile

import check_apk_billing as checker

POOLAKEY = "Lir/cafebazaar/poolakey/Payment;"
MYKET = "Lir/myket/billingclient/IabHelper;"


def make_dex(defined=(), referenced=()):
    """A minimal dex holding only the tables that the checker reads."""
    strings = [*defined, *referenced]
    n = len(strings)
    string_ids = 0x70
    type_ids = string_ids + 4 * n
    class_defs = type_ids + 4 * n
    data_off = class_defs + 32 * len(defined)
    header = bytearray(0x70)
    header[:8] = b"dex\n035\0"
    for offset, value in (
        (0x38, n), (0x3C, string_ids), (0x40, n), (0x44, type_ids),
        (0x60, len(defined)), (0x64, class_defs),
    ):
        struct.pack_into("<I", header, offset, value)
    blob, offsets = b"", []
    for text in strings:
        offsets.append(data_off + len(blob))
        blob += bytes([len(text)]) + text.encode() + b"\0"
    return (
        bytes(header)
        + b"".join(struct.pack("<I", o) for o in offsets)
        + b"".join(struct.pack("<I", i) for i in range(n))
        + b"".join(struct.pack("<8I", i, *[0] * 7) for i in range(len(defined)))
        + blob
    )


class CheckApkBillingTest(unittest.TestCase):
    def run_check(self, flavor, *dexes):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "app.apk")
            with zipfile.ZipFile(path, "w") as apk:
                for i, dex in enumerate(dexes):
                    apk.writestr(f"classes{i + 1 if i else ''}.dex", dex)
            with contextlib.redirect_stdout(io.StringIO()):
                return checker.check(flavor, path)

    def test_each_flavor_with_only_its_sdk_passes(self):
        self.assertEqual(self.run_check("mock", make_dex(["La/B;"])), [])
        self.assertEqual(self.run_check("bazaar", make_dex([POOLAKEY])), [])
        self.assertEqual(self.run_check("myket", make_dex([MYKET])), [])

    def test_missing_sdk_fails_even_when_referenced(self):
        for flavor, name in (("bazaar", POOLAKEY), ("myket", MYKET)):
            self.assertTrue(self.run_check(flavor, make_dex(["La/B;"], [name])))

    def test_foreign_sdk_fails_in_any_dex(self):
        clean = make_dex(["La/B;"])
        self.assertTrue(self.run_check("mock", clean, make_dex([POOLAKEY])))
        self.assertTrue(self.run_check("mock", make_dex(referenced=[MYKET])))
        self.assertTrue(self.run_check("bazaar", make_dex([POOLAKEY, MYKET])))
        self.assertTrue(self.run_check("myket", make_dex([MYKET, POOLAKEY])))

    def test_apk_without_dex_fails(self):
        self.assertTrue(self.run_check("mock"))


if __name__ == "__main__":
    unittest.main()
