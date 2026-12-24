"""StopWatch OTA domain-C tests (2026-12-11): production pure logic,
the own-key flash gate with throwaway keys, and the dev-signed build
artifact guard. No production key, endpoint or device is touched."""
from __future__ import annotations

import contextlib
import importlib.util
import io
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "stopwatch_ota_guard", ROOT / "tools/stopwatch_ota_guard.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True)


class LogicTest(unittest.TestCase):
    def test_production_logic(self) -> None:
        cc = shutil.which("clang") or shutil.which("cc")
        if not cc:
            self.skipTest("no C compiler")
        with tempfile.TemporaryDirectory() as name:
            binary = Path(name) / "logic"
            built = run(cc, "-std=c11", "-Wall", "-Wextra", "-Werror",
                        "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                        str(ROOT / "tests/stopwatch_ota_logic_test.c"),
                        str(ROOT / "main/ota_logic.c"), "-o", str(binary))
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            ran = run(str(binary))
            self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
            self.assertIn("0 failures", ran.stdout)
            built = run(cc, "-std=c11", "-Wall", "-Wextra", "-Werror",
                        "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                        str(ROOT / "tests/stopwatch_ota_manifest_test.c"),
                        str(ROOT / "main/ota_logic.c"), "-o", str(binary))
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            ran = run(str(binary))
            self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
            self.assertIn("59 checks, 0 failures", ran.stdout)


class GuardTest(unittest.TestCase):
    def setUp(self) -> None:
        if not shutil.which("openssl"):
            self.skipTest("no openssl")
        try:
            self.espsecure = guard.find_espsecure(None)
        except guard.Refused:
            self.skipTest("no espsecure")
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.keys = {}
        for name in ("own", "other"):
            priv, pub = self.dir / f"{name}.pem", self.dir / f"{name}_pub.pem"
            self.assertEqual(run("openssl", "genpkey", "-algorithm", "RSA",
                                 "-pkeyopt", "rsa_keygen_bits:3072",
                                 "-out", str(priv)).returncode, 0)
            self.assertEqual(run("openssl", "pkey", "-in", str(priv),
                                 "-pubout", "-out", str(pub)).returncode, 0)
            self.keys[name] = (priv, pub)
        image = self.dir / "app-unsigned.bin"
        image.write_bytes(b"\xe9" + bytes(range(256)) * 64)
        self.unsigned = image
        self.signed = self.dir / "app-own.bin"
        signed = run(self.espsecure, "sign-data", "--version", "2",
                     "--keyfile", str(self.keys["own"][0]),
                     "--output", str(self.signed), str(image))
        self.assertEqual(signed.returncode, 0, signed.stdout + signed.stderr)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_own_signed_passes_and_everything_else_is_refused(self) -> None:
        own_priv, own_pub = self.keys["own"]
        _, other_pub = self.keys["other"]
        guard.check(self.signed, own_pub, self.espsecure)  # must not raise
        with self.assertRaises(guard.Refused):   # wrong key
            guard.check(self.signed, other_pub, self.espsecure)
        with self.assertRaises(guard.Refused):   # unsigned
            guard.check(self.unsigned, own_pub, self.espsecure)
        tampered = self.dir / "tampered.bin"
        data = bytearray(self.signed.read_bytes()); data[100] ^= 1
        tampered.write_bytes(data)
        with self.assertRaises(guard.Refused):
            guard.check(tampered, own_pub, self.espsecure)
        with self.assertRaises(guard.Refused):   # private key never taken
            guard.check(self.signed, own_priv, self.espsecure)
        dev_named = self.dir / "app.bin.dev-signed-NOT-FLASHABLE"
        dev_named.write_bytes(self.signed.read_bytes())
        with self.assertRaises(guard.Refused):
            guard.check(dev_named, own_pub, self.espsecure)
        # The dev-key fingerprint itself: pretend the throwaway key is it.
        real = guard.DEV_PUB_SHA256
        guard.DEV_PUB_SHA256 = guard.public_key_der_sha256(own_pub)
        try:
            with self.assertRaises(guard.Refused):
                guard.check(self.signed, own_pub, self.espsecure)
        finally:
            guard.DEV_PUB_SHA256 = real

    def test_run_never_executes_the_flash_command_on_refusal(self) -> None:
        marker = self.dir / "flashed"
        _, other_pub = self.keys["other"]
        rc = guard.main(["run", "--image", str(self.signed),
                         "--public-key", str(other_pub),
                         "--espsecure", self.espsecure,
                         "--", sys.executable, "-c",
                         f"open({str(marker)!r},'w').write('x')"])
        self.assertEqual(rc, 2)
        self.assertFalse(marker.exists())

    def _run_guard(self, image, pub, command, *extra):
        return guard.main(["run", "--image", str(image),
                           "--public-key", str(pub),
                           "--espsecure", self.espsecure, *extra,
                           "--", *command])

    def test_run_is_bound_to_the_verified_image(self) -> None:
        # Review 2026-12-11 #3: verifying A must never flash B.
        _, own_pub = self.keys["own"]
        other = self.dir / "other-app.bin"
        other.write_bytes(self.unsigned.read_bytes())
        marker = self.dir / "flashed"
        dump = [sys.executable, "-c",
                "import pathlib,sys; pathlib.Path(sys.argv[1]).write_bytes("
                "pathlib.Path(sys.argv[2]).read_bytes())", str(marker)]
        # B only, A nowhere in the command: refused, nothing runs.
        self.assertEqual(self._run_guard(self.signed, own_pub,
                                         dump + [str(other)]), 2)
        self.assertFalse(marker.exists())
        # A present but an undeclared second .bin rides along: refused.
        self.assertEqual(self._run_guard(self.signed, own_pub,
                                         dump + [str(self.signed), str(other)]), 2)
        self.assertFalse(marker.exists())
        # No image token at all: refused.
        self.assertEqual(self._run_guard(self.signed, own_pub,
                                         [sys.executable, "-c", "pass"]), 2)
        # The verified image itself: runs, and what ran read A's bytes
        # (from the gate's verified snapshot, not a re-read of the path).
        self.assertEqual(self._run_guard(self.signed, own_pub,
                                         dump + [str(self.signed)]), 0)
        self.assertEqual(marker.read_bytes(), self.signed.read_bytes())
        # A declared extra binary (bootloader/partition table) is allowed.
        marker.unlink()
        self.assertEqual(self._run_guard(
            self.signed, own_pub, dump + [str(self.signed), str(other)],
            "--allow-extra-bin", str(other)), 0)
        self.assertEqual(marker.read_bytes(), self.signed.read_bytes())

    def test_pinned_public_key_fingerprint(self) -> None:
        _, own_pub = self.keys["own"]
        _, other_pub = self.keys["other"]
        pin = guard.public_key_der_sha256(own_pub)
        guard.check(self.signed, own_pub, self.espsecure, pin_sha256=pin)
        guard.check(self.signed, own_pub, self.espsecure, pin_sha256=pin.upper())
        with self.assertRaises(guard.Refused):   # any self-made keypair no longer passes
            guard.check(self.signed, own_pub, self.espsecure,
                        pin_sha256=guard.public_key_der_sha256(other_pub))
        with self.assertRaises(guard.Refused):   # a malformed pin is not ignored
            guard.check(self.signed, own_pub, self.espsecure, pin_sha256="xyz")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            guard.check(self.signed, own_pub, self.espsecure)
        self.assertIn("WARNING", err.getvalue())
        self.assertIn("not pinned", err.getvalue())

    def test_image_larger_than_the_ota_slot_is_refused(self) -> None:
        _, own_pub = self.keys["own"]
        with self.assertRaises(guard.Refused):
            guard.check(self.signed, own_pub, self.espsecure,
                        partition_size=self.signed.stat().st_size - 1)


class BuildArtifactTest(unittest.TestCase):
    def test_dev_signed_binary_leaves_the_flashable_name(self) -> None:
        if not shutil.which("cmake"):
            self.skipTest("no cmake")
        with tempfile.TemporaryDirectory() as name:
            binary = Path(name) / "muse-gadget.bin"
            binary.write_bytes(b"dev-signed")
            ran = run("cmake", f"-DSIGNED_BIN={binary}", "-P",
                      str(ROOT / "cmake/stopwatch_dev_signed_guard.cmake"))
            self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
            self.assertFalse(binary.exists())
            self.assertTrue(Path(str(binary) + ".dev-signed-NOT-FLASHABLE").exists())
            # Idempotent: a build with nothing signed is not an error.
            self.assertEqual(run("cmake", f"-DSIGNED_BIN={binary}", "-P",
                                 str(ROOT / "cmake/stopwatch_dev_signed_guard.cmake")).returncode, 0)


if __name__ == "__main__":
    unittest.main()
