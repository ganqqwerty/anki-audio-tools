#!/usr/bin/env python3
"""Check a thin release's packaged wheels and downloaded tools on the host OS."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import subprocess
import sys
import tempfile
import types
import wave
import zipfile
from pathlib import Path
from typing import Any

from verify_dereverb_native import verify as verify_dereverb


def _check_wheels(addon_dir: Path, package_name: str) -> dict[str, Any]:
    vendor = importlib.import_module(package_name + ".vendor_runtime")
    site_packages = vendor.activate_vendor(addon_dir)
    assert site_packages is not None, "No packaged wheels for this platform"
    numpy = importlib.import_module("numpy")
    parselmouth = importlib.import_module("parselmouth")
    pedalboard = importlib.import_module("pedalboard")
    for module in (numpy, parselmouth, pedalboard):
        assert Path(module.__file__).is_relative_to(site_packages), module.__file__
    sound = parselmouth.Sound(
        numpy.sin(2 * numpy.pi * 220 * numpy.arange(16000) / 16000),
        sampling_frequency=16000,
    )
    frequencies = sound.to_pitch().selected_array["frequency"]
    pitch = float(numpy.median(frequencies[frequencies > 0]))
    assert abs(pitch - 220) < 2, pitch
    return {
        "numpy_version": numpy.__version__,
        "pedalboard_version": pedalboard.__version__,
        "parselmouth_version": parselmouth.__version__,
        "loaded_from_packaged_wheels": True,
        "pitch_hz": pitch,
    }


def _check_native_tools(runtime_root: Path, entries: dict[str, Any]) -> dict[str, Any]:
    probes = {}
    for name, entry in entries.items():
        executable = runtime_root / entry["path"]
        result = subprocess.run(
            [str(executable), *entry.get("diagnostic_args", ["--version"])],
            capture_output=True, text=True, timeout=120,
        )
        probes[name] = {
            "returncode": result.returncode,
            "output": (result.stdout + result.stderr)[:1500],
        }
        assert result.returncode == 0, (name, probes[name])
        print("Native probe passed:", name, flush=True)
    return probes


def _check_encoding(root: Path, runtime_root: Path, entries: dict[str, Any]) -> dict[str, Any]:
    wav = root / "tone.wav"
    subprocess.run([
        str(runtime_root / entries["ffmpeg"]["path"]), "-v", "error", "-f", "lavfi",
        "-i", "sine=frequency=440:duration=0.3", "-c:a", "pcm_s16le", str(wav),
    ], check=True, capture_output=True, timeout=30)
    probe = subprocess.run([
        str(runtime_root / entries["ffprobe"]["path"]), "-v", "error", "-show_streams",
        "-of", "json", str(wav),
    ], check=True, capture_output=True, text=True, timeout=30)
    stream = json.loads(probe.stdout)["streams"][0]
    assert stream["codec_name"] == "pcm_s16le"
    return {key: stream[key] for key in ("codec_name", "sample_rate", "channels", "duration")}


def _check_dialogue(package_name: str) -> dict[str, int]:
    """Run the optional ONNX graph through the packaged platform library."""
    engine = importlib.import_module(package_name + ".audio_bandit")
    clip = Path(__file__).resolve().parents[1] / "e2e" / "fixtures" / "audio" / "3d8ca69aee6_input_48k_mono.wav"
    with wave.open(str(clip), "rb") as speech:
        speech.setpos(48000)
        pcm = speech.readframes(48000)
    result = engine.separate_dialogue(pcm)
    assert len(result) == len(pcm)
    assert any(result), "Bandit returned silence for known speech"
    assert result != pcm, "Bandit bypassed extraction"
    return {"speech_samples": len(result) // 2}


def validate_native_release(archive: Path, report: dict[str, Any]) -> None:
    """Install the archive in isolation and exercise its native dependencies."""
    # Windows keeps imported native wheel DLLs open until this process exits.
    with tempfile.TemporaryDirectory(prefix="aqe-release-native-", ignore_cleanup_errors=True) as temp:
        root = Path(temp)
        addon_dir = root / "1000000002"
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(addon_dir)
        package = types.ModuleType("release_validation_addon")
        package.__path__ = [str(addon_dir)]
        sys.modules[package.__name__] = package
        report["wheels"] = _check_wheels(addon_dir, package.__name__)
        installer = importlib.import_module(package.__name__ + ".runtime_install")
        state = installer.ensure_runtime(addon_dir, force_verify=True)
        assert state["phase"] == "ready", state
        report["platform"] = state["platform"]
        report["runtime_manifest_id"] = state["runtime_manifest_id"]
        manifest = json.loads((addon_dir / "bin/runtime_manifest.json").read_text())
        entries = manifest["targets"][state["platform"]]["tools"]
        runtime_root = Path(state["runtime_root"])
        report["native_probes"] = _check_native_tools(runtime_root, entries)
        report["encoded_audio"] = _check_encoding(root, runtime_root, entries)
        report["dialogue"] = _check_dialogue(package.__name__)
        dereverb_report = root / "dereverb.json"
        verify_dereverb(dereverb_report, runtime_root / entries["ffmpeg"]["path"], addon_dir)
        report["dereverb"] = json.loads(dereverb_report.read_text())


def main() -> None:
    """Write a JSON report even when a native release check fails."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    archive = args.archive.resolve()
    report: dict[str, Any] = {
        "archive": str(archive),
        "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
        "python": sys.version,
        "scope": "Packaged wheels, pitch analysis, native tools, WAV encoding, Dialogue and all de-reverb engines",
        "status": "failed",
    }
    try:
        validate_native_release(archive, report)
        report["status"] = "passed"
    finally:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + "\n")
    print("Packaged native acceptance passed:", args.report)


if __name__ == "__main__":
    main()
