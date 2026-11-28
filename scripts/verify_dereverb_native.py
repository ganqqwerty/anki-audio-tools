"""Exercise each bundled speech de-reverb engine on a native release host."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import math
import platform
import sys
import tempfile
import types
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADDON = ROOT / "addon/anki_audio_quick_editor"


def _ffmpeg(target: str, root: Path) -> Path:
    metadata = json.loads((ROOT / "runtime_release.lock.json").read_text())["targets"][target]
    pack = metadata["runtime_pack"]
    archive = root / "runtime.zip"
    urllib.request.urlretrieve(pack["url"], archive)
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == pack["sha256"]
    filename = target + ("/ffmpeg.exe" if target.startswith("windows") else "/ffmpeg")
    with zipfile.ZipFile(archive) as bundle:
        payload = bundle.read(filename)
    expected = next(item for item in metadata["files"] if item["path"] == filename)
    assert hashlib.sha256(payload).hexdigest() == expected["sha256"]
    executable = root / Path(filename).name
    executable.write_bytes(payload)
    executable.chmod(0o755)
    return executable


def verify(report_path: Path, ffmpeg_path: Path | None, addon_path: Path = ADDON) -> None:
    """Load the packaged NumPy wheels and run real engines on audio edge cases."""
    package = types.ModuleType("dereverb_native_addon")
    package.__path__ = [str(addon_path)]
    sys.modules[package.__name__] = package
    vendor = importlib.import_module(package.__name__ + ".vendor_runtime")
    vendor.activate_vendor(addon_path)
    engines = importlib.import_module(package.__name__ + ".audio_dereverb_engines")
    pcm = importlib.import_module(package.__name__ + ".audio_dereverb_pcm")
    settings = importlib.import_module(package.__name__ + ".audio_dereverb_settings")
    target = engines.current_platform_key()
    report = {"platform": target, "host": platform.platform(), "status": "failed", "cases": []}
    try:
        with tempfile.TemporaryDirectory(prefix="aqe-dereverb-native-") as directory:
            root = Path(directory)
            ffmpeg = ffmpeg_path or _ffmpeg(target, root)
            speech, speech_rate = pcm.read_pcm16(ROOT / "e2e/fixtures/audio/3d8ca69aee6_input_48k_mono.wav")
            for algorithm in ("localvqe", "nara_wpe", "cathar"):
                work = root / f"{algorithm}-speech"
                work.mkdir()
                source, output = work / "source.wav", work / "result.wav"
                pcm.write_pcm16(source, speech, speech_rate)
                engines.process_dereverb_wav(source, output, settings.DereverbSettings(algorithm=algorithm, mix=1.0), ffmpeg)
                result, output_rate = pcm.read_pcm16(output)
                assert output_rate == speech_rate
                assert len(result[0]) == len(speech[0])
                assert max(map(abs, result[0])) > 0.01, "Speech was silenced at full mix"
                assert sum((a-b)**2 for a, b in zip(result[0], speech[0], strict=True)) > 1e-5, "Engine did not process speech"
                report["cases"].append({"engine": algorithm, "fixture": "speech", "samples": len(speech[0])})
                for rate, channel_count, length in ((16000, 1, 24007), (44100, 2, 44117), (48000, 1, 97)):
                    work = root / f"{algorithm}-{rate}"
                    work.mkdir()
                    signal = [0.2 * math.sin(2 * math.pi * 179 * n / rate) * (n % (rate // 2) < rate // 3) for n in range(length)]
                    channels = [signal] if channel_count == 1 else [signal, [x * 0.5 for x in signal]]
                    source, output = work / "source.wav", work / "result.wav"
                    pcm.write_pcm16(source, channels, rate)
                    before = source.read_bytes()
                    engines.process_dereverb_wav(source, output, settings.DereverbSettings(algorithm=algorithm), ffmpeg)
                    result, output_rate = pcm.read_pcm16(output)
                    assert source.read_bytes() == before, "Source changed"
                    assert output_rate == rate
                    assert len(result) == channel_count
                    assert all(len(channel) == length for channel in result)
                    assert all(math.isfinite(x) and abs(x) <= 1 for channel in result for x in channel)
                    assert max(map(abs, result[0])) > 0.01, "Voice was silenced"
                    report["cases"].append({"engine": algorithm, "rate": rate, "channels": channel_count, "samples": length})
                    print("Passed:", algorithm, rate, channel_count, length, flush=True)
            report["status"] = "passed"
    finally:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--ffmpeg", type=Path)
    args = parser.parse_args()
    verify(args.report, args.ffmpeg)
