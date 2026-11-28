"""Focused tests for toolbar visibility migration behavior."""

from __future__ import annotations

import pytest

from anki_audio_quick_editor.config_migration import (
    CURRENT_CONFIG_VERSION,
    migrate_config,
)


def _defaults() -> dict[str, object]:
    return {
        "_config_version": CURRENT_CONFIG_VERSION,
        "visible_editor_buttons": ["aqe:play", "aqe:settings"],
        "editor_button_modes": {
            "aqe:play": "icon",
            "aqe:chorusing-previous": "icon",
            "aqe:chorusing-next": "icon",
            "aqe:record-voice": "icon",
            "aqe:play-recording": "icon",
            "aqe:share-recording": "icon",
            "aqe:show-recording-file": "icon",
            "aqe:settings": "icon",
        },
    }


@pytest.mark.parametrize("previous_version", [None, 1, 2])
def test_upgrade_adds_dereverb_once_and_then_respects_hiding(previous_version) -> None:
    defaults = _defaults()
    defaults["visible_editor_buttons"] = ["aqe:play", "aqe:dereverb", "aqe:settings"]
    defaults["editor_button_modes"] = {"aqe:play": "icon", "aqe:dereverb": "text", "aqe:settings": "icon"}
    old = {"visible_editor_buttons": ["aqe:play", "aqe:settings"]}
    if previous_version is not None:
        old["_config_version"] = previous_version
    upgraded, changed = migrate_config(old, defaults)
    assert changed
    assert upgraded["visible_editor_buttons"] == ["aqe:play", "aqe:dereverb", "aqe:settings"]
    assert old["visible_editor_buttons"] == ["aqe:play", "aqe:settings"]
    upgraded["visible_editor_buttons"].remove("aqe:dereverb")
    again, changed = migrate_config(upgraded, defaults)
    assert not changed
    assert "aqe:dereverb" not in again["visible_editor_buttons"]


def test_keeps_supported_default_hidden_visible_editor_buttons() -> None:
    user = {
        "_config_version": CURRENT_CONFIG_VERSION,
        "visible_editor_buttons": ["aqe:play", "aqe:record-voice", "aqe:settings"],
    }

    migrated, changed = migrate_config(user, _defaults())

    assert changed is True
    assert migrated["visible_editor_buttons"] == [
        "aqe:play",
        "aqe:record-voice",
        "aqe:play-recording",
        "aqe:share-recording",
        "aqe:show-recording-file",
        "aqe:settings",
    ]


def test_normalizes_partial_recording_panel_visibility() -> None:
    user = {
        "_config_version": CURRENT_CONFIG_VERSION,
        "visible_editor_buttons": ["aqe:play", "aqe:play-recording", "aqe:settings"],
    }

    migrated, changed = migrate_config(user, _defaults())

    assert changed is True
    assert migrated["visible_editor_buttons"] == [
        "aqe:play",
        "aqe:record-voice",
        "aqe:play-recording",
        "aqe:share-recording",
        "aqe:show-recording-file",
        "aqe:settings",
    ]


def test_preserves_partial_chorusing_panel_visibility() -> None:
    user = {
        "_config_version": CURRENT_CONFIG_VERSION,
        "visible_editor_buttons": ["aqe:play", "aqe:chorusing-previous", "aqe:settings"],
    }

    migrated, changed = migrate_config(user, _defaults())

    assert changed is True
    assert migrated["visible_editor_buttons"] == [
        "aqe:play",
        "aqe:chorusing-previous",
        "aqe:settings",
    ]
