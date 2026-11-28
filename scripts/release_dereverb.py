"""Verify the immutable speech de-reverb payload in source and release archives."""
from __future__ import annotations

import hashlib
import json
import zipfile
from collections.abc import Callable
from pathlib import Path

PREFIX = "vendor/dereverb/"
TARGETS = ("macos-arm64", "macos-x86_64", "windows-x86_64")


def verify_payload(read: Callable[[str], bytes]) -> None:
    """Reject incomplete or changed engine/model payloads for any supported target."""
    lock = json.loads(read(PREFIX + "assets.lock.json"))
    required = {"localvqe-v1.2.gguf"}
    for target in TARGETS:
        suffix = ".exe" if target.startswith("windows") else ""
        required.update(f"{target}/{tool}{suffix}" for tool in ("localvqe", "cathar"))
    if set(lock["files"]) != required:
        raise ValueError("De-reverb lock must contain both binaries for all three platforms and the voice model")
    for name, expected in lock["files"].items():
        payload = read(PREFIX + name)
        if len(payload) != expected["size"] or hashlib.sha256(payload).hexdigest() != expected["sha256"]:
            raise ValueError(f"De-reverb release payload does not match its lock: {name}")
    for name in ("LOCALVQE-LICENSE", "CATHAR-LICENSE-APACHE", "CATHAR-LICENSE-MIT"):
        if not read(PREFIX + name):
            raise ValueError(f"Missing de-reverb license: {name}")
    for name in ("wpe.py", "LICENSE"):
        if not read("vendor/nara_wpe/" + name):
            raise ValueError(f"Missing NARA-WPE source or license: {name}")


def verify_source(addon: Path) -> None:
    """Check the exact assets that source staging will copy into the add-on."""
    verify_payload(lambda name: (addon / name).read_bytes())


def verify_archive(archive: Path) -> None:
    """Check packaged bytes, including native executable permissions."""
    with zipfile.ZipFile(archive) as package:
        verify_payload(package.read)
        for target in TARGETS[:2]:
            for tool in ("localvqe", "cathar"):
                entry = package.getinfo(f"{PREFIX}{target}/{tool}")
                if not (entry.external_attr >> 16) & 0o111:
                    raise ValueError(f"De-reverb executable permission missing: {entry.filename}")
