import contextlib
import io
import os
import struct
import tempfile
import unittest
import zipfile
from unittest import mock

import check_apk_native as checker


def make_elf(aligns=(16384,), bits=64):
    """A minimal ELF holding only the header and the program headers."""
    header = bytearray(64)
    header[:6] = b"\x7fELF" + bytes([2 if bits == 64 else 1, 1])
    size = 56 if bits == 64 else 32
    if bits == 64:
        struct.pack_into("<Q", header, 0x20, 64)
        struct.pack_into("<HH", header, 0x36, size, len(aligns) + 1)
    else:
        struct.pack_into("<I", header, 0x1C, 64)
        struct.pack_into("<HH", header, 0x2A, size, len(aligns) + 1)
    # A non-LOAD header with a small alignment comes first and must be ignored.
    table = b""
    for kind, align in ((6, 8), *((1, a) for a in aligns)):
        entry = bytearray(size)
        struct.pack_into("<I", entry, 0, kind)
        if bits == 64:
            struct.pack_into("<Q", entry, 0x30, align)
        else:
            struct.pack_into("<I", entry, 0x1C, align)
        table += entry
    return bytes(header) + table


class ApkTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "a.apk")

    def apk(self, entries, stored=False, offset=None):
        """Writes entries; with offset, pads the first one to start there."""
        with zipfile.ZipFile(self.path, "w") as out:
            for name, data in entries:
                info = zipfile.ZipInfo(name)
                info.compress_type = (
                    zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
                )
                if offset is not None:
                    pad = offset - 30 - len(name) - 4
                    info.extra = struct.pack("<HH", 0xD935, pad) + bytes(pad)
                    offset = None
                out.writestr(info, data)

    def check(self, libs=None):
        with contextlib.redirect_stdout(io.StringIO()):
            return checker.check(self.path, libs)

    def test_reads_load_segments_of_both_classes(self):
        for bits in (32, 64):
            elf = make_elf((4096, 65536), bits)
            self.assertEqual(checker.load_alignments(elf), [4096, 65536])
        for bad in (b"", b"MZ" + bytes(80), make_elf(())):
            with self.assertRaises(ValueError):
                checker.load_alignments(bad)

    def test_64_bit_libraries_need_16_kb_segments(self):
        for abi in checker.ABIS_64:
            self.apk([(f"lib/{abi}/liba.so", make_elf((65536, 4096)))])
            self.assertIn("aligned to 4096", self.check()[0])
        self.apk([("lib/arm64-v8a/liba.so", make_elf((16384, 65536)))])
        self.assertEqual(self.check(), [])

    def test_32_bit_libraries_are_not_judged(self):
        self.apk([("lib/armeabi-v7a/liba.so", make_elf((4096,), 32))], stored=True)
        self.assertEqual(self.check(), [])

    def test_a_stored_library_must_start_on_a_page(self):
        entry = [("lib/x86_64/liba.so", make_elf())]
        self.apk(entry, stored=True, offset=checker.PAGE)
        self.assertEqual(self.check("stored"), [])
        self.apk(entry, stored=True, offset=4096)
        self.assertIn("offset 4096", self.check()[0])
        # Compressed, the place in the file does not matter.
        self.apk(entry, offset=4096)
        self.assertEqual(self.check("compressed"), [])
        self.assertIn("expected stored", self.check("stored")[0])

    def test_installed_size_counts_only_libraries_that_are_unpacked(self):
        elf = make_elf() + bytes(100_000)
        entries = [("lib/x86_64/liba.so", elf), ("assets/x", bytes(5000))]
        self.apk(entries)
        size = os.path.getsize(self.path)
        self.assertEqual(checker.installed_bytes(self.path), size + len(elf))
        with mock.patch.object(checker, "INSTALLED_LIMIT", size + len(elf)):
            self.assertEqual(self.check(), [])
        with mock.patch.object(checker, "INSTALLED_LIMIT", size + len(elf) - 1):
            self.assertIn("installed size", self.check()[0])
        self.apk(entries, stored=True)
        self.assertEqual(
            checker.installed_bytes(self.path), os.path.getsize(self.path)
        )

    def test_exit_codes(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.apk([("lib/x86_64/liba.so", make_elf())])
            self.assertEqual(checker.main([self.path]), 0)
            self.apk([("classes.dex", b"x")])
            self.assertEqual(checker.main([self.path]), 1)


if __name__ == "__main__":
    unittest.main()
