"""Negative controls for desktop audio release evidence."""

import hashlib
import json
from pathlib import Path

import pytest
from scripts.check_audio_results import (
    NAMES,
    ROOT,
    TARGETS,
    measurements_pass,
    verify_results,
)


def test_desktop_matrix_matches_runtime_targets():
    targets = json.loads((ROOT / "runtime_release.lock.json").read_text(encoding="utf-8"))["targets"]
    assert set(TARGETS.values()) == set(targets)
    workflow = (ROOT / ".github/workflows/audio-desktop.yml").read_text(encoding="utf-8")
    for target in targets:
        assert f"- target: {target}" in workflow
    for line in workflow.splitlines():
        if line.strip().startswith("e2e/"):
            assert (ROOT / line.strip()).is_file()


def test_missing_wrong_or_stale_runner_fails(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("GITHUB_RUN_ID", "42")
    target = "windows-x86_64"
    with pytest.raises(FileNotFoundError):
        verify_results(tmp_path, target, 12)
    path = tmp_path / f"{NAMES[0]}.json"
    row = {"system": "Windows", "arch": "AMD64", "anki": "25.9.4", "run": "41",
           "runtimeLock": hashlib.sha256((ROOT / "runtime_release.lock.json").read_bytes()).hexdigest()}
    path.write_text(json.dumps(row), encoding="utf-8")
    with pytest.raises(ValueError, match="ran on"):
        verify_results(tmp_path, "macos-arm64", 12)
    with pytest.raises(ValueError, match="Stale"):
        verify_results(tmp_path, target, 12)


def test_no_short_soak_or_missing_pitch_or_stale_audio():
    assert not measurements_pass("mp3", {"passed": True}, 12)
    row = {"pass": True, "passes": 12, "segments": [{"kind": "content"}] * 12}
    assert measurements_pass("repeat-0", row, 12)
    assert not measurements_pass("repeat-0", row, 100)
    assert not measurements_pass("pitch-full", {"audioEdgesMs": [], "errorsMs": []}, 12)
    assert "pitch-stall" in NAMES
    assert not measurements_pass("pitch-stall", {
        "audioEdgesMs": [730, 1430, 1980, 2780], "errorsMs": [295, 294, 297, 292],
        "worstMs": 297, "medianMs": 294.5,
    }, 12)
    assert not measurements_pass("edit-gap", {"passed": True, "gains": [-15, -15, 0]}, 12)
