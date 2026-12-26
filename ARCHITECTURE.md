# Architecture

## Overview

Anki Audio Quick Editor keeps the human-facing architecture doc short and puts the executable source of truth in code:

- architecture contracts live in [`tests/test_architecture/contracts.py`](tests/test_architecture/contracts.py) and its domain files ([`contract_audio.py`](tests/test_architecture/contract_audio.py), [`contract_core.py`](tests/test_architecture/contract_core.py), [`contract_ui.py`](tests/test_architecture/contract_ui.py), [`contract_editor/`](tests/test_architecture/contract_editor/))
- module inspection lives in [`tests/test_architecture/inspection.py`](tests/test_architecture/inspection.py)
- pass/fail enforcement lives in [`tests/test_architecture/`](tests/test_architecture/)
- quick inspection: `python3 scripts/dev.py architecture-report`
- import-linter enforcement: `python3 scripts/dev.py arch`
- full local architecture enforcement: `python3 scripts/dev.py test`

## Architecture Diagrams And Archives

Human-readable diagrams live in [`docs/graphs/`](docs/graphs/). They are generated from scripts, not edited by hand:

- `python3 scripts/dev.py graphs-python`
- `python3 scripts/dev.py graphs-svelte`
- `python3 scripts/dev.py graphs-bridge`
- `python3 scripts/dev.py graphs-webview`
- `python3 scripts/dev.py graphs-all`
- `python3 scripts/dev.py graphs-check`

For documentation audits, run `python3 scripts/dev.py graphs-archive`. It writes a date-stamped machine-readable snapshot under [`docs/archive/architecture_diagrams/`](docs/archive/architecture_diagrams/) with module catalogs, layer assignments, WebView injection surfaces, bridge commands, and cross-module relationships.

Use that archive to understand current connections before updating prose. Keep executable contracts and tests authoritative for allowed dependencies and side effects; generated diagrams explain what currently connects, while `tests/test_architecture/` explains what is allowed and why.

## Contract-Driven Architecture

Every production module has an executable contract declared in one of the domain files above. Each contract specifies:

- **layer** — which of the 5 runtime layers the module belongs to
- **allowed add-on dependencies** — which other add-on modules it may import
- **allowed side effects** — which of the 12 classified side effects it may perform (e.g. `SUBPROCESS_RUN`, `MEDIA_WRITE`, `GUI_HOOK_REGISTRATION`)
- **forbidden imports** — prefixes that must not appear

This is a data structure, not documentation. When you add or move a module, update its contract entry; the architecture tests enforce it. See [`contract_schema.py`](tests/test_architecture/contract_schema.py) for the `ModuleContract` dataclass, `Layer` enum, and `SideEffect` enum.

## Runtime Layers

| Layer | Responsibility |
|-------|---------|----------------|
| Entry point | Startup hook registration, menu setup, config action |
| Import-safe core | Logic that stays safe to inspect and test without loading Anki runtime objects |
| UI adapters | User-facing Browser/editor/reviewer behavior that touches Anki, Qt, playback, taskman, and media APIs |
| Settings shell | Thin `QDialog` + `AnkiWebView` host only |
| Settings backend | Bridge dispatch and startup state |

## Sub-Packages

Three sub-packages contain groups of related modules:

- [`editor_frontend/`](addon/anki_audio_quick_editor/editor_frontend/) — Python-side bridge to the Svelte editor-inline WebView (busy state, playback eval, graph refresh, status, types)
- [`recorder/`](addon/anki_audio_quick_editor/recorder/) — application-scoped recorder model/service plus native capture adapters; the service is the only owner of live recorder handles
- [`settings/`](addon/anki_audio_quick_editor/settings/) — Settings dialog backend commands, async operations, and initial state

## Bootstrap Hooks

`__init__.py` registers these startup callbacks on `gui_hooks.main_window_did_init`:

- `_migrate_config`
- `_setup_file_logging`
- `_apply_log_level`
- `_setup_editor_integration`
- `_setup_browser_integration`
- `_setup_reviewer_integration`
- `_setup_managed_runtime`
- `_setup_menu`

`editor_integration.py` registers editor hooks for field control injection and bridge commands. `browser_integration.py` registers `browser_menus_did_init` and `browser_will_show_context_menu` so the batch action is available from the Browser Cards menu and row context menu.

## Editor Flow

1. `__init__.py` registers editor integration during `main_window_did_init`.
2. `editor_integration.py` attaches `aqe:*` bridge commands on `editor_did_init`.
3. `editor_ui.py` injects the committed editor Svelte bundle near fields containing supported `[sound:...]` tags through `editor_will_load_note`.
4. The editor bundle mounts one compact Svelte control surface per audio field, including an SVG prosody visualizer, and requests async analysis for the current referenced media.
5. `prosody_analyzer.py` uses optional Parselmouth/Praat when available and falls back to ffmpeg-decoded PCM pitch/intensity analysis otherwise.
6. Processing button presses update an `AudioEditState` for the current field, including speed, volume, and pause-shortening edits, then render a new file with `audio_processor.py`.
7. Special transform controls call external cleanup tools through `audio_processor.py`, including DeepFilterNet, RNNoise, DPDFNet Lite, and Sherpa Spleeter voice extraction from the managed runtime or development fallback. Dialogue runs Bandit v2 in the same background processing flow.
8. `editor_integration.py` writes the result through Anki's media manager and replaces the first supported sound reference in the field.
9. Editor and learner-take playback use the WebView HTML-audio transport. The frontend command coordinator stops and quiesces that transport before processing, recording, undo, recovery conversion, or source replacement crosses into Python.
10. Undo restores the previous generated reference and edit state without deleting generated media. Persistent undo survives editor close/reopen via `editor_persistent_undo.py`.

The editor modification-button contract, quick-setting defaults, known exceptions, and e2e coverage map live in [`EDITOR_MODIFICATION_BUTTON_BEHAVIOR_RULES.md`](EDITOR_MODIFICATION_BUTTON_BEHAVIOR_RULES.md).

## Playback, Practice, And Recording Ownership

Inline-editor media behavior has three explicit domains:

- The transport model and identity policy live under [`settings_ui/src/editor-inline/transport/`](settings_ui/src/editor-inline/transport/). [`html-audio-session-controller.ts`](settings_ui/src/editor-inline/html-audio-session-controller.ts) is the sole transport transition/state writer; the audio-element adapter, event queue, resource registry, invariant recovery, logging, and field projection are narrow effect collaborators.
- Pure once, repeat, chorusing, and record-once decisions live under [`settings_ui/src/editor-inline/practice/`](settings_ui/src/editor-inline/practice/). The practice runtime owns program IDs and wait/countdown timers and can request transport or recorder commands, but it cannot touch DOM, bridge, stores, or media elements.
- Python recording lifecycle and live native handles live under [`addon/anki_audio_quick_editor/recorder/`](addon/anki_audio_quick_editor/recorder/). One application-scoped service owns start, stop, cancellation, finalization, analysis handoff, and finalized takes; editor adapters receive snapshots and commands, never the controller handle.

An accepted transport failure receives a failure identity and is delivered once to the field-owning practice run, which decides the terminal program transition. Passive media-readiness failures do not replace a stable edit error; failures from an accepted playback request remain user-visible and may expose an identity-bound recovery action. Recorder commands carry an explicit field target, and frontend practice binds the backend attempt ID from generated recorder snapshots instead of relying on transient field focus.

`editor-command-coordinator.ts` establishes cross-domain stop/cancel ordering before source-mutating commands. Python revalidates recorder exclusion and the authoritative editor/note/field/backend-media generation immediately before mutation, so a stale frontend request cannot gain authority.

Lifecycle-bearing cross-language messages are schema-first in [`contracts/communication.schema.json`](contracts/communication.schema.json): pending editor intents and terminal receipts, recorder commands/snapshots, and source-mutation commands. Post-edit autoplay is a retryable bootstrap delivery owned by the Python adapter until its terminal receipt; its program is explicitly `once` or `repeat`, and repeat carries the configured pause across the WebView remount. Media readiness and playback state remain frontend transport facts. Python does not mirror HTML playback state.

**ARCH-RC4-2:** The HTML-audio reducer dispatches source and metadata events to `html-audio-session-machine-helpers.ts` and playback events to `html-audio-session-playback-transitions.ts`. These functions return state and effects without touching the audio element. The controller still owns effect execution, resource checks, and transport identity.

## Batchable Operations

**ARCH-RC4-1:** Pause-removal stages share typed path, runtime-tool, and diagnostic objects from `audio_pause_pipeline_context.py`. Each run owns these objects. The render stage writes through the same diagnostic lists and manifest callback, so error reports retain the full processing history.

Shared batchable operations are the authoritative single source of truth for cross-UI operations. They are defined in [`audio_operations.py`](addon/anki_audio_quick_editor/audio_operations.py).
Current operation names are intentionally owned by [`audio_operations.py`](addon/anki_audio_quick_editor/audio_operations.py). Do not duplicate the list here; adapters should consume shared operation metadata so editor and Browser batch semantics stay aligned.

Rules:

- New batch-capable behavior must be introduced as an import-safe shared operation before it is wired into the editor bridge or Browser dialog.
- Editor bridge strings such as `aqe:faster` are adapter concerns only and must map into shared operations through `editor_actions.py`.
- Browser batch workflows and editor processing must share the same operation semantics for all transform operations.
- Batch runs are single-operation only. Users compose multi-step workflows by running separate jobs sequentially.
- Single-field audio transforms replace the first supported sound reference. Browser normalization processes every supported marker in the checked fields.
- `graph` remains special: it analyzes the selected source field and appends an SVG reference to a chosen target field.

## Preset audio and model timing

The editor, Browser and triggers share `audio_processing_preset_runner.py`. The runner keeps the intended media name separate from temporary PCM WAV files. Convert selects the output format. Smaller needs a real MP3 to verify its size. After a successful Smaller step that MP3 supplies the settings for later edits. The runner removes temporary files on failure and hands only the final result to the caller.

`audio_output_policy.py` uses the original stream to choose the sample rate and channel count where the target supports them. It reuses compressed bitrates only for the same codec. Model input WAVs and generated hum WAVs describe the working signal, so their raw bitrates do not set the final quality.

For Dialogue, `audio_dialogue.py` decodes 48 kHz mono PCM and checks the result before it encodes or publishes any new file. It skips a result at or below −70 dBFS RMS or at least 35 dB below the input. This check catches near silence. It cannot detect every missing word.

`audio_bandit.py` uses NumPy for a 2,048-sample Hann transform with a 512-sample hop. Clips up to eight seconds use one inference pass. Longer clips use eight-second windows with a one-second crossfade. `audio_bandit_session.py` binds the ONNX Runtime C API from the Sherpa runtime. Editor and batch workers share a single session and take turns to limit memory use. `runtime_bandit.py` checks the model size and hash before loading it on first use.

The model wrappers preserve speech at the end of a clip. DeepFilterNet receives a reflected tail through its last frame. RNNoise receives two extra frames and the renderer removes its 960-sample delay at 48 kHz. DPDFNet and Voice Only receive extra context at their own sample rates. The wrappers check the returned length before the final encode.

`audio_normalization.py` measures loudness and true peak with FFmpeg. For clips under 400 ms, it pads only the analysis input. It applies one gain to the original duration. The preset step and the Browser's multi-field operation use the same limits.

## Pause Shortening Pipeline

The shared `remove_pauses` operation uses one cut-only render pipeline for Silencedetect and Silero VAD. Aggressiveness is a UI preset layer over detector-specific Advanced Params.

1. `audio_processor.py` remains the side-effect boundary for ffmpeg, DPDFNet, Silero VAD, and artifact filesystem writes.
2. `audio_pause_settings.py` owns preset values, clamps, and active-param selection. `audio_pipeline.py` stays import-safe planning code for detector interval parsing, speech-gap merging, cut-only timelines, filter scripts, and retained run names.
3. Editor and Browser adapters pass `<addon_dir>/aqe_artifacts` into `render_audio(...)` so each pause-shortening run keeps its own provenance directory.
4. The pipeline renders `01_working_original.wav` from the original source. Optional DPDFNet preprocessing cleans only the detector input. The renderer reads `01_working_original.wav`.
5. Silencedetect receives the configured dB threshold and minimum silence. Silero VAD receives threshold, minimum silence, and minimum speech, then its speech intervals are inverted to removable pause intervals. Shared post-processing merges too-short speech islands and filters too-short silences.
6. The planner keeps 50 ms next to each speech boundary. It skips gaps too small for those margins and stops if no audio would survive. Browser and trigger operations skip the whole item in this case. Invalid detector output remains an error. Both automatic and manual cuts fade for up to 3 ms inside each new edge. The fades preserve selection times.
7. The artifact directory retains the working WAV, detector input, optional denoised detector input, raw detector metadata, detected and removed interval JSON, cut timeline JSON, generated `filter_complex` script, final output copy, and `manifest.json`.
8. Failures keep the partial artifact directory, record a pause-pipeline support incident, and leave the note unchanged.

## Managed Runtime Assets

Release add-ons are thin. `bin/runtime_manifest.json` ships with supported targets, a runtime manifest ID, version-pinned GitHub Release asset URLs, runtime pack SHA-256 values, pack sizes, and the expected extracted file list with sizes, hashes, and executable-bit metadata.

Runtime installation is managed by `runtime_manager.py` and `runtime_manifest.py`:

1. Startup schedules `ensure_runtime_async()` after diagnostics and logging are initialized.
2. Runtime files are extracted under `user_files/runtime/<runtime_manifest_id>/<platform>/`, while persisted state lives in `user_files/runtime_state.json`.
3. The manifest ID is derived from required payload metadata instead of the add-on version, so add-on updates reuse an unchanged runtime.
4. Downloads use `*.download` temp files, verify the runtime pack SHA-256, extract only manifest-listed paths, reject unknown or unsafe zip members, verify extracted file hashes, set executable bits where needed, and promote the runtime atomically.
5. Runtime lookup order is configured path, managed downloaded runtime, package `bin/` development fallback, then `PATH` for `ffmpeg`, `ffprobe`, and `deep-filter`.
6. Startup and Diagnostics share status through `runtime_status`; manual repair uses the `runtime_install` async operation.

## Browser Batch Operations Flow

1. `browser_integration.py` adds `Run Audio Batch Operation...` to the Browser Cards menu and context menu.
2. The Browser selection is deduplicated to note IDs before processing.
3. `browser_dialog.py` hosts an `AnkiWebView` shell for the committed Browser batch Svelte bundle through `webview_shell.py`, while `browser_dialog_state.py` builds import-safe initial state and decodes generated contract payloads.
4. Batch bridge commands use the shared `bridge:{ command, payload }` envelope decoded by `webview_bridge.py`.
5. The Svelte app renders the operation selector plus source and target field controls from the union of selected-note fields, grouped by note type. Python also supplies the subset of fields containing sound markers for normalization.
6. Normalization requires explicit field selections by note type. Other operations require one source field. Target field selection is required only for operations whose metadata requires it.
7. Batch execution runs with `mw.taskman.run_in_background(..., uses_collection=True)` and posts progress/log updates back to the WebView on the main thread.
8. `batch_operations.py` handles import-safe per-note decisions: missing required fields, empty source fields, and unsupported sound references are skips; missing media and analysis/render/write/update exceptions are failures.
9. For multi-field normalization, `batch_normalization.py` calls `audio_normalization.py` and stages all outputs before writing media. The existing multi-field conflict check guards one update per note. For single-field transforms, only the first supported `[sound:...]` reference in the source field is used. The transformed audio is written to Anki media and replaces that source-field reference in place.
10. For `denoise`, batch parameters select the suppressor (`standard`, `rnnoise`, `dpdfnet`, `voice_only` or `dialogue`). DPDFNet also accepts the operation-local aggressiveness value that maps to `--attn-limit-db`.
11. For `graph`, the generated SVG is written to Anki media and appended to the chosen target field as an `<img>` reference.
12. `prosody_cache.py` shares cached analysis between editor and batch paths, while `prosody_svg.py` renders deterministic UTF-8 SVG media using the current pitch/intensity style.
13. Successful updates are merged into one custom Anki undo entry where Anki supports it. Cancellation stops before the next note, leaving completed writes intact.

## Settings Flow

1. Python renders HTML containing `window.__INITIAL_STATE__` through the shared `webview_shell.py` renderer.
2. The committed `settings_bundle.js` mounts the settings Svelte app.
3. The app sends commands through the shared `bridge:{ command, payload }` envelope in [`settings_ui/src/lib/bridge.ts`](settings_ui/src/lib/bridge.ts).
4. [`settings/commands.py`](addon/anki_audio_quick_editor/settings/commands.py) decodes commands with `webview_bridge.py` and handles save/reset/log/async operations.
5. Python sends async completion events back via `webview.eval(...)`.
6. Diagnostics exposes managed runtime status plus an Install/Repair Runtime action backed by `runtime_status` and `runtime_install`.
7. Settings, editor, and batch frontend diagnostics all pass through `frontend_logs.py` before being recorded in runtime diagnostics.

## Config

Config defaults are stored in [`config.json`](addon/anki_audio_quick_editor/config.json) and validated by [`config.schema.json`](addon/anki_audio_quick_editor/config.schema.json). Migration into user config `meta.json` is handled by [`config_migration.py`](addon/anki_audio_quick_editor/config_migration.py).

`editor_button_visibility.py` keeps `visible_editor_buttons` normalization import-safe for startup migration and Settings saves. Editor split-button choices are field-local runtime overrides. Settings provide defaults; changing a split-button value in one editor field does not write back to persisted config or other fields unless the user promotes that field's quick setting to defaults. See [`EDITOR_MODIFICATION_BUTTON_BEHAVIOR_RULES.md`](EDITOR_MODIFICATION_BUTTON_BEHAVIOR_RULES.md) for the full contract.

## Source Of Truth

Use these commands when changing architecture or boundaries:

- `python3 scripts/dev.py architecture-report`
- `python3 scripts/dev.py arch`
- `python3 scripts/dev.py test`
- `python3 scripts/dev.py test-e2e`

The canonical module contracts and allowed side effects are defined in [`tests/test_architecture/contracts.py`](tests/test_architecture/contracts.py) and its domain files. Keep those files authoritative and keep this document descriptive.

When you think you need to change boundaries, ask the user and provide justification.

## Import-Linter Contracts

| Contract | Source modules | Forbidden modules |
|----------|----------------|-------------------|
| `import-safe-no-upper-layers` | Import-safe helper modules, including recorder model/service leaf modules, batch visualization, Browser batch state, runtime asset management, toolbar visibility normalization, shared WebView bridge/shell helpers, frontend log handling, and prosody rendering/cache modules | Browser/editor UI modules and settings backend modules |
| `settings-backend-no-ui` | Settings backend modules (`settings.commands`, async command/operation handlers, and initial state) | `editor_integration` |

## Enforced Rules

The enforced rules are located in [`tests/test_architecture/`](tests/test_architecture/). The list below is a principle summary, not a replacement for the tests:
- Import policy, addon dependency policy, and side-effect policy are enforced by executable module contracts.
- Python bridge command registration and injected editor UI commands must stay in sync.
- Editor TypeScript/Svelte source is part of that bridge-command sync check, not only Python injection code.
- Editor panel command buttons must stay accepted by settings visibility/display-mode config.
- Inline editor field, control, recording, and visualizer runtime state must stay canonical in typed frontend modules (`field-state-store.ts`, `editor-control-state.ts`, `recording-state-store.ts`, `visualizer-runtime-state.ts`). DOM `dataset` attributes are only a derived projection for CSS, compatibility, and tests, or an input for Anki DOM identity/discovery.
- Rules 39-50 enforce the playback/recording ownership model: dependency direction, direct HTML-media capability ownership, sole transport writer, practice purity, DOM tombstones, exhaustive identities, recorder package/handle ownership, generated lifecycle contracts, deleted playback-mirror tombstones, public API boundaries, and production validator wiring.
- Transport source, attempt, and failure identities are exhaustive and stale facts fail closed. Runtime, field, source, effect, timer, and recorder-handle resources must be released by their owning domain before identity changes.
- Shared batch operations must stay free of editor bridge strings and editor-adapter imports.
- Optional analysis dependencies such as Parselmouth must stay isolated to their backend module and never become package-level imports.
- The settings shell must stay a thin `QDialog` + `AnkiWebView` wrapper.
- Every production module must have an executable contract entry.
- Broad exception handlers must stay in the function-qualified architecture allowlist with a reason.

When a boundary becomes important enough to explain, make it executable in tests first. This keeps the documentation focused on the principle and the test suite responsible for the exact rule.


### Reviewed bug fixes: history, triggers, and recording ownership

**ARCH-FIX-1:** In-memory history entries carry the optional persistent operation ID. Undo, Redo, and history jumps update those journal rows in one transaction before changing the field. A failed journal write leaves both memory stacks intact. The editor adapter keeps SQLite details outside the history coordinator.

**ARCH-FIX-2:** Trigger scheduling reserves process-local generation tokens and submits one ordered collection task per note event. `trigger_sequence.py` passes only applied predecessor outputs to later rules. It updates handled-source names for successful rules while preserving each rule's output name. Manual source and target changes still fail the existing conflict guards.

**ARCH-FIX-3:** A saved `running` flag does not prove that a worker exists. Scheduling checks process-local liveness. Before applying a trigger output, the worker saves its intended field updates. `trigger_recovery.py` reconciles an abandoned checkpoint only when every intended field matches the current note. The state lock protects read-modify-write operations; a temporary file and atomic replace protect sidecar writes.

**ARCH-FIX-4:** RecorderService removes unpublished capture and analysis files on cancellation or failure. Late worker callbacks retry cleanup. Published paths remain protected after the editor releases its take. Playback practice binds to a source identity, and a fresh learner playback request cancels the prior practice program and its timers.

DR-ARCH-1. The [speech de-reverb pipeline](docs/de-reverb.md) shares settings and rendering across editor, batch, presets, and triggers. Its engine modules stay import-safe; only the existing adapters write note fields and manage history. `contract_dereverb.py` enforces these boundaries.

[Mouth De-click](README.md#remove-mouth-clicks) uses the same renderer for the editor, Browser, presets and triggers. `audio_declick.py` decodes the first audio stream to 32-bit float PCM and checks the frame count before encoding. The built-in filters in `audio_declick_dsp.py` and `audio_declick_filters.py` repair isolated ticks and skip repeated voice pulses. The shared second pass in `audio_declick_spectral.py` detects short bursts in the original signal. It reduces excess energy in the filtered signal while protecting lower frequencies. The renderer applies Strength once across both passes.

Only the isolated `audio_declick_rx.py` process loads the installed RX plug-in. It primes the Audio Unit at the clip's sample rate so the host can compensate for latency. The editor only swaps media after a successful render. See `tests/test_architecture/contract_declick.py`.
