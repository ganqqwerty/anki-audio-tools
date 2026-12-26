"""Only upgrade the untouched factory preset to measured loudness."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest

from anki_audio_quick_editor.audio_processing_presets import presets_from_raw
from anki_audio_quick_editor.config_migration import migrate_config
from anki_audio_quick_editor.contracts_generated import Config

_CONFIG = Path(__file__).resolve().parents[1] / "addon" / "anki_audio_quick_editor" / "config.json"


def _factory_config() -> dict:
    return json.loads(_CONFIG.read_text(encoding="utf-8"))


def _previous_config() -> dict:
    config = _factory_config()
    config["_config_version"] = 3
    preset = config["audio_processing_presets"][0]
    preset["name"] = "Denoise, shorten pauses, louder"
    preset["steps"][-1] = {
        "id": "default_clean_shorter_louder_volume_up",
        "operation": "volume_up",
        "parameters": {"volume_step_db": 15.0},
    }
    return config


def test_upgrades_factory_preset_and_preserves_references_and_manual_gain() -> None:
    defaults = _factory_config()
    user = _previous_config()
    user["volume_step_db"] = 6
    other = deepcopy(user["audio_processing_presets"][0])
    other.update(id="copy", name="Keep fixed gain")
    user["audio_processing_presets"].insert(0, other)
    original = deepcopy(user)

    migrated, changed = migrate_config(user, defaults)

    assert changed
    assert user == original
    assert migrated["volume_step_db"] == 6
    assert migrated["audio_processing_presets"] == [other, *defaults["audio_processing_presets"]]
    custom, factory = presets_from_raw(migrated["audio_processing_presets"])
    assert custom.steps[-1].operation == "volume_up"
    assert factory.id == "default_clean_shorter_louder"
    assert factory.steps[-1].operation == "normalize_volume"
    assert factory.steps[-1].parameters.volume_step_db is None
    assert Config.from_dict(migrated).to_dict()["audio_processing_presets"] == migrated["audio_processing_presets"]
    assert migrate_config(migrated, defaults) == (migrated, False)


def test_upgrade_avoids_conflict_with_a_custom_name() -> None:
    user = _previous_config()
    custom = deepcopy(_factory_config()["audio_processing_presets"][0])
    custom["id"] = "custom"
    user["audio_processing_presets"].append(custom)
    migrated, _ = migrate_config(user, _factory_config())
    factory, saved = presets_from_raw(migrated["audio_processing_presets"])
    assert factory.steps[-1].operation == "normalize_volume"
    assert saved.name == custom["name"]
    assert saved.id == custom["id"]


@pytest.mark.parametrize("customization", ["name", "gain", "denoise", "graph", "removed"])
def test_leaves_custom_presets_untouched(customization: str) -> None:
    user = _previous_config()
    preset = user["audio_processing_presets"][0]
    if customization == "name":
        preset["name"] = "My preset"
    elif customization == "gain":
        preset["steps"][-1]["parameters"]["volume_step_db"] = 9
    elif customization == "denoise":
        preset["steps"][0]["parameters"]["denoise_algorithm"] = "dpdfnet"
    elif customization == "graph":
        preset["graph"]["enabled"] = True
    else:
        user["audio_processing_presets"] = []
    migrated, _ = migrate_config(user, _factory_config())
    assert migrated["audio_processing_presets"] == user["audio_processing_presets"]
