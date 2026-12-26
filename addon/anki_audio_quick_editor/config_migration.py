"""Config migration helpers for Anki Audio Quick Editor."""

from __future__ import annotations

import copy
from typing import Any

from .audio_formats import normalize_output_format
from .audio_size_reduction import (
    normalize_size_reduction_bitrate_kbps,
    normalize_size_reduction_channels,
    normalize_size_reduction_mode,
    normalize_size_reduction_sample_rate_hz,
    size_reduction_encoder_params_for_mode,
)
from .dpdfnet_settings import normalize_dpdfnet_attn_limit_db
from .editor_button_visibility import (
    normalize_visible_editor_buttons,
    supported_visible_editor_button_order,
)
from .editor_history_settings import normalize_editor_history_size

CURRENT_CONFIG_VERSION = 5
PAUSE_DETECTION_ALGORITHMS = frozenset({"silencedetect", "silero_vad"})
V2_DEFAULT_VISIBLE_EDITOR_BUTTONS = ("aqe:delete-selection", "aqe:delete-rest")
_NEW_VISIBLE_BUTTONS = ((3, "aqe:dereverb"), (5, "aqe:declick"))
_CLEAN_PRESET_ID = "default_clean_shorter_louder"


def deep_merge(defaults: dict[str, Any], user: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge user config into defaults without mutating either input."""
    merged = copy.deepcopy(defaults)
    for key, value in user.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def migrate_config(
    user_config: dict[str, Any],
    defaults: dict[str, Any],
) -> tuple[dict[str, Any], bool]:
    """Merge defaults into user config and stamp the current schema version."""
    merged = deep_merge(defaults, user_config)
    changed = merged != user_config
    previous_version = user_config.get("_config_version")
    changed = _append_new_buttons_for_upgrade(merged, defaults, previous_version) or changed
    if not isinstance(previous_version, int) or previous_version < 4:
        changed = _upgrade_factory_preset(merged, defaults) or changed
    changed = _apply_post_merge_migrations(merged, defaults) or changed
    changed = _stamp_current_config_version(merged) or changed

    return merged, changed


def _upgrade_factory_preset(merged: dict[str, Any], defaults: dict[str, Any]) -> bool:
    """Replace the original fixed boost only when the entire factory recipe is intact."""
    presets = merged.get("audio_processing_presets")
    if not isinstance(presets, list):
        return False
    factory = next(
        (item for item in defaults.get("audio_processing_presets", []) if item["id"] == _CLEAN_PRESET_ID),
        None,
    )
    if factory is None:
        return False
    previous = copy.deepcopy(factory)
    previous["name"] = "Denoise, shorten pauses, louder"
    previous["steps"][-1] = {
        "id": "default_clean_shorter_louder_volume_up",
        "operation": "volume_up",
        "parameters": {"volume_step_db": 15.0},
    }
    if previous not in presets:
        return False
    upgraded = copy.deepcopy(factory)
    names = {str(item.get("name", "")).strip().lower() for item in presets if isinstance(item, dict)}
    if upgraded["name"].lower() in names:
        upgraded["name"] = previous["name"]
    presets[presets.index(previous)] = upgraded
    return True


def _append_new_buttons_for_upgrade(
    merged: dict[str, Any], defaults: dict[str, Any], previous_version: Any,
) -> bool:
    """Show each new operation once, then preserve later visibility choices."""
    visible = merged.get("visible_editor_buttons")
    if not isinstance(visible, list):
        return False
    version = previous_version if isinstance(previous_version, int) else 0
    default_buttons = defaults.get("visible_editor_buttons", [])
    changed = False
    for introduced, command in _NEW_VISIBLE_BUTTONS:
        if version < introduced and command not in visible and command in default_buttons:
            visible.append(command)
            changed = True
    return changed


def _apply_post_merge_migrations(
    merged: dict[str, Any],
    defaults: dict[str, Any],
) -> bool:
    changed = False
    changed = _normalize_dpdfnet_limit_setting(merged) or changed
    changed = _normalize_output_format_setting(merged) or changed
    changed = _normalize_size_reduction_mode_setting(merged) or changed
    changed = _normalize_size_reduction_encoder_settings(merged) or changed
    changed = _normalize_pause_detection_algorithm_setting(merged) or changed
    changed = _normalize_editor_history_size_setting(merged) or changed
    changed = _append_v2_visible_editor_button_defaults(merged) or changed
    changed = _normalize_visible_editor_buttons_setting(merged, defaults) or changed
    return _normalize_editor_button_mode_settings(merged, defaults) or changed


def _normalize_dpdfnet_limit_setting(merged: dict[str, Any]) -> bool:
    if "dpdfnet_attn_limit_db" not in merged:
        return False
    normalized_dpdfnet_limit = normalize_dpdfnet_attn_limit_db(
        merged.get("dpdfnet_attn_limit_db")
    )
    if merged.get("dpdfnet_attn_limit_db") == normalized_dpdfnet_limit:
        return False
    merged["dpdfnet_attn_limit_db"] = normalized_dpdfnet_limit
    return True


def _normalize_output_format_setting(merged: dict[str, Any]) -> bool:
    if "output_format" not in merged:
        return False
    normalized_output_format = normalize_output_format(merged.get("output_format"))
    if merged.get("output_format") == normalized_output_format:
        return False
    merged["output_format"] = normalized_output_format
    return True


def _normalize_size_reduction_mode_setting(merged: dict[str, Any]) -> bool:
    if "size_reduction_mode" not in merged:
        return False
    normalized_mode = normalize_size_reduction_mode(merged.get("size_reduction_mode"))
    if merged.get("size_reduction_mode") == normalized_mode:
        return False
    merged["size_reduction_mode"] = normalized_mode
    return True


def _normalize_size_reduction_encoder_settings(merged: dict[str, Any]) -> bool:
    size_reduction_keys = {
        "size_reduction_mode",
        "size_reduction_bitrate_kbps",
        "size_reduction_sample_rate_hz",
        "size_reduction_channels",
    }
    if not size_reduction_keys.intersection(merged):
        return False
    defaults = size_reduction_encoder_params_for_mode(merged.get("size_reduction_mode"))
    updates = {
        "size_reduction_bitrate_kbps": normalize_size_reduction_bitrate_kbps(
            merged.get("size_reduction_bitrate_kbps"),
            defaults.bitrate_kbps,
        ),
        "size_reduction_sample_rate_hz": normalize_size_reduction_sample_rate_hz(
            merged.get("size_reduction_sample_rate_hz"),
            defaults.sample_rate_hz,
        ),
        "size_reduction_channels": normalize_size_reduction_channels(
            merged.get("size_reduction_channels"),
            defaults.channels,
        ),
    }
    changed = False
    for key, value in updates.items():
        if merged.get(key) == value:
            continue
        merged[key] = value
        changed = True
    return changed


def _normalize_pause_detection_algorithm_setting(merged: dict[str, Any]) -> bool:
    if "pause_detection_algorithm" not in merged:
        return False
    value = merged.get("pause_detection_algorithm")
    if value in PAUSE_DETECTION_ALGORITHMS:
        return False
    merged["pause_detection_algorithm"] = "silencedetect"
    return True


def _normalize_editor_history_size_setting(merged: dict[str, Any]) -> bool:
    if "editor_history_size" not in merged:
        return False
    normalized = normalize_editor_history_size(merged.get("editor_history_size"))
    if merged.get("editor_history_size") == normalized:
        return False
    merged["editor_history_size"] = normalized
    return True


def _normalize_visible_editor_buttons_setting(
    merged: dict[str, Any],
    defaults: dict[str, Any],
) -> bool:
    visible_buttons = merged.get("visible_editor_buttons")
    button_order = supported_visible_editor_button_order(defaults)
    if not isinstance(visible_buttons, list) or not button_order:
        return False

    normalized = normalize_visible_editor_buttons(visible_buttons, button_order)
    if normalized == visible_buttons:
        return False
    merged["visible_editor_buttons"] = normalized
    return True


def _append_v2_visible_editor_button_defaults(merged: dict[str, Any]) -> bool:
    visible_buttons = merged.get("visible_editor_buttons")
    if not isinstance(visible_buttons, list):
        return False

    version = merged.get("_config_version")
    if isinstance(version, int) and version >= 2:
        return False

    changed = False
    for button in V2_DEFAULT_VISIBLE_EDITOR_BUTTONS:
        if button in visible_buttons:
            continue
        visible_buttons.append(button)
        changed = True
    return changed


def _normalize_editor_button_mode_settings(
    merged: dict[str, Any],
    defaults: dict[str, Any],
) -> bool:
    return _normalize_editor_button_modes(merged.get("editor_button_modes"), defaults)


def _stamp_current_config_version(merged: dict[str, Any]) -> bool:
    if merged.get("_config_version") == CURRENT_CONFIG_VERSION:
        return False
    merged["_config_version"] = CURRENT_CONFIG_VERSION
    return True


def _normalize_editor_button_modes(
    button_modes: Any,
    defaults: dict[str, Any],
) -> bool:
    default_modes = defaults.get("editor_button_modes")
    if not isinstance(default_modes, dict) or not isinstance(button_modes, dict):
        return False

    changed = False
    invalid_keys = [key for key in button_modes if key not in default_modes]
    for key in invalid_keys:
        button_modes.pop(key, None)
        changed = True

    for command, default_mode in default_modes.items():
        if button_modes.get(command) in {"text", "icon"}:
            continue
        button_modes[command] = default_mode
        changed = True
    return changed
