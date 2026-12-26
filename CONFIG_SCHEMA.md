# Config Schema Reference

Audio Quick Editor config lives in [`addon/anki_audio_quick_editor/config.json`](addon/anki_audio_quick_editor/config.json) and is validated by [`addon/anki_audio_quick_editor/config.schema.json`](addon/anki_audio_quick_editor/config.schema.json).

## Fields

Fields are explained in the schema and should not be duplicated here. The schema is the durable source of truth because it is executable: `python3 scripts/dev.py config-schema` validates the committed defaults, and generated Python/TypeScript contracts consume the same shapes where config crosses WebView boundaries.

When a new key is added, keep the contract narrow enough to reject invalid persisted values. Prefer enums, numeric ranges, and explicit object shapes over broad `string`, `number`, or free-form object contracts unless the runtime genuinely accepts arbitrary data.

## Access Pattern

The `denoise_algorithm` value `dialogue` selects Bandit v2. It works in the saved default, a preset step and a trigger rule. The existing `voice_only` value still selects Spleeter. No migration or new toolbar button is needed.

Read config through `mw.addonManager.getConfig(addon_id)` in Anki-facing modules. Merge defaults through `config_migration.migrate_config()` during startup so old user `meta.json` files get normalized before runtime code consumes them.

Pause shortening has one persisted detector choice plus algorithm-specific advanced parameter defaults. The user-facing `pause_aggressiveness` value is a preset layer over those advanced values; Settings, editor quick settings, and Browser Bulk can also send operation-local active values as `pause_threshold`, `pause_min_silence_seconds`, `pause_min_speech_seconds`, and `pause_preprocess_denoise`. Operation-local values do not mutate persisted config. Both Silencedetect and Silero VAD can optionally denoise detector input with DPDFNet, but final edits are always rendered from the original working audio. The planner cuts eligible pauses and leaves 50 ms beside speech. The persisted `repeat_pause_seconds`, `chorusing_pause_seconds`, `chorusing_auto_advance_by_default`, `chorusing_auto_advance_repeats`, `chorusing_marker_interval_ms`, `share_target`, `output_format`, and `editor_button_modes` values are editor defaults; changes made in split-button menus are field-local until promoted to defaults and do not otherwise write back to config. Batch operations can also send operation-local target format, denoise, and pause values. The persisted `visible_editor_buttons` value controls later editor panel command renders, including main toolbar commands and selection delete actions; an empty list hides every configurable panel command button, including Settings. `aqe:record-voice` and `aqe:play-recording` are normalized as one Record / Play yours panel: either command in the list shows both, and hiding the panel removes both. DPDFNet denoise uses the persisted `dpdfnet_attn_limit_db` value by default, and editor or batch DPDFNet selections can send an operation-local override. Pause shortening stores retained provenance under `<addon_dir>/aqe_artifacts/<run_id>/`; this artifact location is not currently configurable.

For the full mapping from persisted defaults to editor buttons, field-local quick settings, generated files, and editor/batch parity expectations, see [`EDITOR_MODIFICATION_BUTTON_BEHAVIOR_RULES.md`](EDITOR_MODIFICATION_BUTTON_BEHAVIOR_RULES.md).

DR-CONFIG-1. Speech de-reverb adds six validated `dereverb_*` defaults. Editor, batch, presets, and triggers share the same values. See [Speech de-reverb](docs/de-reverb.md) for ranges and override behavior.

CFG-DEREVERB-2. Config version 3 adds the De-reverb button once on upgrade. The migration keeps other toolbar choices and respects later removal of the new button.

Config version 4 replaces the fixed +15 dB step in the original factory preset with `normalize_volume`. It upgrades only an exact match and keeps the preset ID so triggers still work. It leaves edited or deleted presets and manual volume settings alone. The new step takes no parameters.

Config version 5 adds `aqe:declick` to the toolbar once. Users can hide it later. The editor, Browser, presets and triggers share `declick_algorithm`, `declick_sensitivity`, `declick_strength` and `declick_max_click_ms`. The default is Speech with the Dialogue preset. RX ignores the click length. The add-on stores no plug-in path or license key.
