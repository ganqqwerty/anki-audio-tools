"""Reject releases that omit or corrupt any platform's speech engines."""
import hashlib
import json
import zipfile

import pytest
from scripts.release_dereverb import PREFIX, TARGETS, verify_archive, verify_payload


def _payload():
    files = {"localvqe-v1.2.gguf": b"voice model"}
    for target in TARGETS:
        for tool in ("localvqe", "cathar"):
            suffix = ".exe" if target.startswith("windows") else ""
            files[f"{target}/{tool}{suffix}"] = f"{target}-{tool}".encode()
    lock = {"files": {name: {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)} for name, data in files.items()}}
    payload = {PREFIX + name: data for name, data in files.items()}
    payload[PREFIX + "assets.lock.json"] = json.dumps(lock).encode()
    for name in ("LOCALVQE-LICENSE", "CATHAR-LICENSE-APACHE", "CATHAR-LICENSE-MIT"):
        payload[PREFIX + name] = b"license text"
    payload["vendor/nara_wpe/wpe.py"] = b"numerical core"
    payload["vendor/nara_wpe/LICENSE"] = b"MIT"
    return payload


def test_all_platform_payload_is_required():
    payload = _payload()
    verify_payload(payload.__getitem__)
    del payload[PREFIX + "windows-x86_64/localvqe.exe"]
    with pytest.raises(KeyError, match="windows-x86_64/localvqe.exe"):
        verify_payload(payload.__getitem__)


def test_changed_binary_is_rejected():
    payload = _payload()
    payload[PREFIX + "macos-x86_64/cathar"] += b"changed"
    with pytest.raises(ValueError, match="does not match"):
        verify_payload(payload.__getitem__)


def test_archive_checks_executable_permissions(tmp_path):
    archive = tmp_path / "release.ankiaddon"
    with zipfile.ZipFile(archive, "w") as package:
        for name, data in _payload().items():
            entry = zipfile.ZipInfo(name)
            entry.external_attr = 0o100644 << 16
            package.writestr(entry, data)
    with pytest.raises(ValueError, match="permission missing"):
        verify_archive(archive)
