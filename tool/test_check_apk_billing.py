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
    def run_check(self, *dexes, adtest=False):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "app.apk")
            with zipfile.ZipFile(path, "w") as apk:
                for i, dex in enumerate(dexes):
                    apk.writestr(f"classes{i + 1 if i else ''}.dex", dex)
            return checker.check(path, adtest)

    def test_an_apk_without_an_sdk_passes(self):
        # The app's own store names are no trace of an SDK.
        self.assertEqual(self.run_check(make_dex(["La/B;"], ["bazaar", "myket"])), [])

    def test_either_sdk_fails_defined_or_referenced_in_any_dex(self):
        clean = make_dex(["La/B;"])
        for name in (POOLAKEY, MYKET):
            self.assertTrue(self.run_check(make_dex([name])))
            self.assertTrue(self.run_check(clean, make_dex(referenced=[name])))

    def test_the_names_that_outlive_renaming_fail(self):
        for name in (
            "com.farsitel.bazaar",
            "ir.cafebazaar.pardakht.InAppBillingService.BIND",
            "ir.mservices.market.BILLING",
        ):
            self.assertTrue(self.run_check(make_dex(["La/B;"], [name])), name)

    def test_adtest_lets_the_two_store_app_names_through_and_no_more(self):
        dex = make_dex(["La/B;"], list(checker.ADTEST_NAMES))
        self.assertEqual(self.run_check(dex, adtest=True), [])
        self.assertTrue(self.run_check(dex))
        for name in (
            POOLAKEY, MYKET, "ir.mservices.market.BILLING",
            "com.farsitel.bazaar.permission.PAY_THROUGH_BAZAAR",
            "ir.cafebazaar.pardakht.InAppBillingService.BIND",
        ):
            self.assertTrue(self.run_check(make_dex([name]), adtest=True), name)

    def test_apk_without_dex_fails(self):
        self.assertTrue(self.run_check())


if __name__ == "__main__":
    unittest.main()
