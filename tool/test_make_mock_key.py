"""Runs tool/make_mock_key.sh with throwaway keys in temporary folders."""

import base64
import hashlib
import os
import pathlib
import shutil
import ssl
import stat
import subprocess
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parent / "make_mock_key.sh"


def run(*args, cwd=None, **env):
    return subprocess.run(
        ["bash", str(SCRIPT), *map(str, args)],
        capture_output=True,
        text=True,
        cwd=cwd,
        env={**os.environ, **env},
    )


@unittest.skipUnless(shutil.which("openssl") and shutil.which("bash"), "needs openssl")
class MakeKeyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.dir = pathlib.Path(folder.name)
        cls.key = cls.dir / "key"
        cls.done = run(cls.key)

    def read(self, name):
        return (self.key / name).read_text()

    def test_files_are_private_and_only_these(self):
        self.assertEqual(self.done.returncode, 0, self.done.stderr)
        self.assertEqual(stat.S_IMODE(self.key.stat().st_mode), 0o700)
        names = {p.name: stat.S_IMODE(p.stat().st_mode) for p in self.key.iterdir()}
        self.assertEqual(
            names,
            dict.fromkeys(
                ("mock.p12", "keystore.base64", "keystore.password", "certificate.sha256"),
                0o600,
            ),
        )

    def test_no_secret_is_printed(self):
        said = self.done.stdout + self.done.stderr
        password, encoded = self.read("keystore.password"), self.read("keystore.base64")
        self.assertRegex(password, r"^[0-9a-f]{64}$")
        self.assertNotIn(password, said)
        self.assertNotIn(encoded[100:140], said)
        self.assertNotIn("\n", encoded)
        self.assertEqual(base64.b64decode(encoded), (self.key / "mock.p12").read_bytes())

    def test_certificate_and_printed_fingerprint(self):
        pem = subprocess.run(
            ["openssl", "pkcs12", "-in", self.key / "mock.p12", "-nokeys",
             "-passin", f"file:{self.key / 'keystore.password'}"],
            capture_output=True, text=True, check=True,
        ).stdout  # fmt: skip
        pem = pem[pem.index("-----BEGIN") : pem.index("-----END CERTIFICATE-----") + 25]
        digest = hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest()
        self.assertEqual(self.read("certificate.sha256"), digest + "\n")
        self.assertIn(digest, self.done.stdout)
        text = subprocess.run(
            ["openssl", "x509", "-noout", "-subject", "-text"],
            input=pem, capture_output=True, text=True, check=True,
        ).stdout  # fmt: skip
        self.assertIn("mock test only - not for release", text)
        self.assertIn("3072 bit", text)
        self.assertNotIn("emailAddress", text)

    @unittest.skipUnless(shutil.which("keytool"), "needs keytool")
    def test_java_reads_it(self):
        listed = subprocess.run(
            ["keytool", "-list", "-v", "-storetype", "PKCS12",
             "-keystore", self.key / "mock.p12",
             "-storepass:file", self.key / "keystore.password"],
            capture_output=True, text=True,
        )  # fmt: skip
        self.assertEqual(listed.returncode, 0, listed.stdout + listed.stderr)
        self.assertIn("Alias name: mock", listed.stdout)
        self.assertIn("PrivateKeyEntry", listed.stdout)
        digest = self.read("certificate.sha256").strip().upper()
        self.assertIn(":".join(digest[i : i + 2] for i in range(0, 64, 2)), listed.stdout)

    def test_refuses_an_existing_folder_and_keeps_it(self):
        again = run(self.key)
        self.assertNotEqual(again.returncode, 0)
        self.assertTrue((self.key / "mock.p12").is_file())

    def test_refuses_inside_a_git_checkout(self):
        for marker in ("folder", "file"):
            checkout = self.dir / f"checkout-{marker}"
            (checkout / "sub").mkdir(parents=True)
            if marker == "folder":
                (checkout / ".git").mkdir()
            else:
                (checkout / ".git").write_text("gitdir: elsewhere")
            link = self.dir / f"link-{marker}"
            link.symlink_to(checkout / "sub")
            for target, cwd in (
                (checkout / "key", None),
                (checkout / "sub/key", None),
                (link / "key", None),
                ("key", checkout),
            ):
                done = run(target, cwd=cwd)
                self.assertNotEqual(done.returncode, 0, target)
                self.assertIn("inside the git checkout", done.stderr)
            self.assertEqual(list((checkout / "sub").iterdir()), [])

    def test_a_failing_openssl_leaves_nothing(self):
        fake = self.dir / "bin"
        fake.mkdir()
        (fake / "openssl").write_text(
            '#!/bin/sh\n[ "$1" = rand ] && { printf "%064d\\n" 0; exit 0; }\nexit 1\n'
        )
        (fake / "openssl").chmod(0o755)
        done = run(self.dir / "broken", PATH=f"{fake}{os.pathsep}{os.environ['PATH']}")
        self.assertNotEqual(done.returncode, 0)
        self.assertFalse((self.dir / "broken").exists())


if __name__ == "__main__":
    unittest.main()
