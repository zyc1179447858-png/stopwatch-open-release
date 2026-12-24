#!/usr/bin/env python3
"""StopWatch flash gate: only an own-key-signed image may be flashed.

The build's default signed binary carries the repository's public dev
key; USB-flashing it breaks the OTA trust chain (the running app then
trusts the dev key, 2026-12-11). A dev StopWatch build now renames that
binary to *.dev-signed-NOT-FLASHABLE.bin (cmake/validate_config.cmake),
and this gate is the positive check before any flash or OTA staging:

  stopwatch_ota_guard.py check --image own.bin --public-key own_pub.pem
  stopwatch_ota_guard.py run   --image own.bin --public-key own_pub.pem \
      -- esptool ... write-flash 0x20000 own.bin

Public key only -- a private-key file is refused, never read for use.
The key must not be the repository dev key (public-key fingerprint from
cmake/signing_key.cmake), and espsecure must verify the image's secure
boot v2 signature block against it. Any doubt exits non-zero and the
flash command never runs.

`run` is bound to the verified image (independent review 2026-12-11 #3:
verifying A used to flash whatever B the command named). The command
must name the verified image exactly once and no other binary, unless
each extra is declared with --allow-extra-bin (bootloader / partition
table); the gate then substitutes its own verified snapshot of the
image, so the bytes flashed are the bytes checked even if the path is
swapped in between. Pin the own key with --pin-sha256 (or
STOPWATCH_OWN_PUB_SHA256, the SHA-256 of its SubjectPublicKeyInfo DER):
unpinned, any non-dev keypair passes and the gate says so loudly. The
image must also fit the OTA slot (--partition-size, default the 4M
ota_0/ota_1 of partitions_muse.csv).
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import os
from pathlib import Path
import shutil
import re
import subprocess
import sys
import tempfile

# cmake/signing_key.cmake MUSE_DEV_KEY_PUB_SHA256: SHA-256 of the dev
# key's SubjectPublicKeyInfo DER.
DEV_PUB_SHA256 = "ad81bb60d2b0428e64da51fbe748c33053bc16ff7191c5078acc75ed95adc66b"

OTA_SLOT_BYTES = 0x400000   # partitions_muse.csv ota_0/ota_1, 4M each


class Refused(Exception):
    pass


def public_key_der_sha256(pem: Path) -> str:
    text = pem.read_text()
    if "PRIVATE KEY" in text:
        raise Refused("that is a private key; this gate takes the public key only")
    lines, inside = [], False
    for line in text.splitlines():
        if line.strip() == "-----BEGIN PUBLIC KEY-----":
            inside = True
        elif line.strip() == "-----END PUBLIC KEY-----":
            break
        elif inside:
            lines.append(line.strip())
    if not lines:
        raise Refused("no PUBLIC KEY block")
    return hashlib.sha256(base64.b64decode("".join(lines))).hexdigest()


def find_espsecure(explicit: str | None) -> str:
    for candidate in (explicit, os.environ.get("ESPSECURE"),
                      shutil.which("espsecure"), shutil.which("espsecure.py")):
        if candidate:
            return candidate
    hits = sorted(Path.home().glob(".espressif/python_env/*/bin/espsecure"))
    if hits:
        return str(hits[-1])
    raise Refused("espsecure not found (set ESPSECURE); refusing to guess")


def check(image: Path, public_key: Path, espsecure: str | None = None,
          pin_sha256: str | None = None,
          partition_size: int = OTA_SLOT_BYTES) -> None:
    if not image.is_file() or image.stat().st_size == 0:
        raise Refused(f"no image at {image}")
    if "NOT-FLASHABLE" in image.name:
        raise Refused("dev-signed build artifact; sign the unsigned image with the own key first")
    if image.stat().st_size > partition_size:
        raise Refused(f"image is {image.stat().st_size} bytes, larger than the "
                      f"{partition_size}-byte OTA slot")
    fingerprint = public_key_der_sha256(public_key)
    if fingerprint == DEV_PUB_SHA256:
        raise Refused("that public key is the repository dev key")
    if pin_sha256:
        pin = pin_sha256.strip().lower()
        if not re.fullmatch(r"[0-9a-f]{64}", pin):
            raise Refused("--pin-sha256 is not a SHA-256 fingerprint (64 hex digits)")
        if fingerprint != pin:
            raise Refused("that public key is not the pinned own key "
                          f"(fingerprint {fingerprint})")
    else:
        print("WARNING: own public key not pinned (--pin-sha256 / "
              "STOPWATCH_OWN_PUB_SHA256); any non-dev keypair would pass "
              f"this gate. This key's fingerprint is {fingerprint}",
              file=sys.stderr)
    tool = find_espsecure(espsecure)
    ran = subprocess.run(
        [tool, "verify-signature", "--version", "2",
         "--keyfile", str(public_key), str(image)],
        capture_output=True, text=True)
    if ran.returncode != 0:
        raise Refused("signature does not verify against the own public key "
                      f"(unsigned, dev-signed, or tampered): {(ran.stdout + ran.stderr).strip()[-300:]}")


def _token_path(token: str) -> tuple[str, Path]:
    """A command token split as (prefix, path): 'x.bin' or '--flag=x.bin'."""
    prefix, eq, value = token.partition("=")
    if eq and value:
        return prefix + "=", Path(value)
    return "", Path(token)


def bind_command(command: list[str], image: Path, snapshot: Path,
                 extra_bins: list[Path]) -> list[str]:
    """The command with the verified snapshot in the image's place, or
    Refused: the image named exactly once, and every other binary token
    (an existing .bin / NOT-FLASHABLE file) declared up front."""
    allowed = {p.resolve() for p in extra_bins}
    bound, named = [], 0
    for token in command:
        prefix, path = _token_path(token)
        if path.is_file() and path.resolve() == image.resolve():
            named += 1
            bound.append(prefix + str(snapshot))
            continue
        if (path.is_file() and path.resolve() not in allowed
                and (path.suffix == ".bin" or "NOT-FLASHABLE" in path.name)):
            raise Refused(f"command also names undeclared binary {path}; "
                          "declare it with --allow-extra-bin if it really "
                          "belongs in this flash")
        bound.append(token)
    if named != 1:
        raise Refused(f"command must name the verified image {image} exactly "
                      f"once (it names it {named} times); refusing to run "
                      "a command this gate did not verify")
    return bound

def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("check", "run"))
    parser.add_argument("--image", required=True, type=Path)
    parser.add_argument("--public-key", required=True, type=Path)
    parser.add_argument("--espsecure")
    parser.add_argument("--pin-sha256",
                        default=os.environ.get("STOPWATCH_OWN_PUB_SHA256"),
                        help="SHA-256 of the own public key's SPKI DER")
    parser.add_argument("--partition-size", type=lambda v: int(v, 0),
                        default=OTA_SLOT_BYTES)
    parser.add_argument("--allow-extra-bin", action="append", type=Path,
                        default=[], metavar="PATH",
                        help="a declared extra binary (bootloader, partition table)")
    command = []
    if "--" in argv:
        cut = argv.index("--")
        argv, command = argv[:cut], argv[cut + 1:]
    args = parser.parse_args(argv)
    if args.mode == "run" and not command:
        print("REFUSED: run needs a command after --", file=sys.stderr)
        return 2
    try:
        if args.mode == "check":
            check(args.image, args.public_key, args.espsecure,
                  pin_sha256=args.pin_sha256, partition_size=args.partition_size)
            print(f"OK: {args.image} is signed by the own key (not the dev key)")
            return 0
        # Snapshot first, verify the snapshot, flash the snapshot: the
        # bytes checked are the bytes the command can read.
        with tempfile.TemporaryDirectory(prefix="stopwatch-ota-guard-") as name:
            snapshot = Path(name) / args.image.name
            if args.image.is_file():
                snapshot.write_bytes(args.image.read_bytes())
            check(snapshot, args.public_key, args.espsecure,
                  pin_sha256=args.pin_sha256, partition_size=args.partition_size)
            bound = bind_command(command, args.image, snapshot,
                                 args.allow_extra_bin)
            print(f"OK: {args.image} is signed by the own key (not the dev key)")
            return subprocess.run(bound).returncode
    except Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
