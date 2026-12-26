# WebView & Templates

## Frontend Bundles

The frontend source builds three generated webview bundles:

| Surface | Source entry/root | Generated runtime bundle |
|---------|-------------------|--------------------------|
| Settings dialog | `settings_ui/src/main.ts` -> `settings_ui/src/settings/SettingsApp.svelte` | `addon/anki_audio_quick_editor/templates/settings/settings_bundle.{js,css}` |
| Inline editor controls | `settings_ui/src/editor-inline/main.ts` -> `settings_ui/src/editor-inline/EditorControls.svelte` | `addon/anki_audio_quick_editor/templates/editor/editor_bundle.{js,css}` |
| Browser batch dialog | `settings_ui/src/batch/main.ts` -> `settings_ui/src/batch/BatchApp.svelte` | `addon/anki_audio_quick_editor/templates/batch/batch_bundle.{js,css}` |

Reviewer audio controls reuse the inline editor bundle rather than owning a separate generated template.

Rebuild it with:

```bash
python3 scripts/dev.py build
```

Frontend-dependent test commands also build before they run. `python3 scripts/dev.py test-svelte` rebuilds before validation, while `python3 scripts/dev.py test-e2e` and `python3 scripts/dev.py test-e2e-parallel` preflight the managed runtime and vendored Python wheels before rebuilding and launching Anki e2e tests.

Release packaging also regenerates contracts and all webview bundles before staging files, even when invoked with `--skip-quality-checks`. A release archive should never depend on ignored generated files that happened to be present before the release command started.

This build step is not optional for runtime verification. The Anki editor, settings dialog, and Browser batch dialog load only the generated files in `addon/anki_audio_quick_editor/templates/`; they do not load Vite source files or a dev server. If e2e behavior does not match a TypeScript/Svelte edit, check whether the bundle was regenerated and whether the test was run through `scripts/dev.py`.

Generated bundle files are ignored by git. Commit the source files that produce them, not the generated `settings_bundle.*`, `editor_bundle.*`, or `batch_bundle.*` files.

If a generated bundle such as `addon/anki_audio_quick_editor/templates/editor/editor_bundle.js` conflicts locally, resolve the source files first, then run `python3 scripts/dev.py build`. Do not hand-merge minified or generated bundle content.

Owned JSON communication contracts are schema-first:

- source schema: `contracts/communication.schema.json`
- generated TypeScript: `settings_ui/src/lib/generated/contracts.ts`
- generated Python: `addon/anki_audio_quick_editor/contracts_generated.py`

Generated contract files are ignored by git. Regenerate them with `python3 scripts/dev.py contracts-generate`; `python3 scripts/dev.py contracts-check` verifies local generated files against the schema.

The direct e2e pytest fixture auto-builds missing generated runtime artifacts before it copies the add-on into the temporary numeric package. That prevents startup failures when `contracts_generated.py` or committed template bundles are absent locally. It is only a missing-file recovery path: stale bundles can still make direct `pytest e2e/...` disagree with current `settings_ui/src/**` edits, so `python3 scripts/dev.py test-e2e` remains the canonical command after frontend changes.

Config schema changes usually have several consumers. When adding, renaming, or removing a config key, update the source schema and generated contracts together with the committed default config, Python config migration tests, settings initial-state fixtures, Svelte settings fixtures, and e2e default-config helpers. Run `python3 scripts/dev.py config-schema`, `python3 scripts/dev.py contracts-generate`, and `python3 scripts/dev.py contracts-check` before relying on frontend or e2e results.

## WebView Architecture Sources

Run `python3 scripts/dev.py graphs-archive` before updating WebView architecture prose. The generated `webview-injection.json` records the stable mapping from Anki hooks to Python entrypoints, bridge dispatchers, frontend entries, and generated bundles. `bridge-commands.json` records command context and protocol shape without making this document duplicate the command registry.

Use the archive to understand connections, then point readers back to source and tests for exact behavior. The generated files explain what currently connects; bridge sync tests and generated communication contracts explain what must remain valid.

## Bridge Rules

- Settings JavaScript -> Python commands go through `settings_ui/src/lib/bridge.ts` as `bridge:{ command, payload }` JSON envelopes.
- Inline editor JavaScript -> Python commands go through `settings_ui/src/editor-inline/bridge.ts`.
- Lifecycle-bearing editor messages use the shared `bridge:{ command, payload }` framing with generated pending-intent, recorder, and source-mutation payloads from `contracts/communication.schema.json`; they are decoded by `editor_lifecycle_bridge.py`.
- Browser batch JavaScript -> Python commands go through `settings_ui/src/batch/bridge.ts` as the same `bridge:{ command, payload }` envelope.
- Python decodes settings and batch envelopes through `webview_bridge.py`; commands must use the shared JSON envelope.
- All Python -> JavaScript async callbacks use `window.onAsyncProgress(...)`, `window.onAsyncDone(...)`, or `window.onSaveError(...)`.
- Settings bridge payloads and callback payloads should use the generated contract types rather than ad hoc `Any`/`unknown` shapes.
- Frontend logging reuses `FrontendLogPayload`. Settings and batch send `frontend.log` through the shared envelope; the editor bundle queues payloads on `window.__aqePopFrontendLog()` and notifies Python with `aqe:frontend-log`. Python records all three paths through `frontend_logs.py`.
- Always `json.dumps()` values before interpolating them into `webview.eval(...)`.
- Inline editor controls are injected from Python via `editor_ui.py`, which embeds the generated editor bundle and field-index config.
- Processing presets are defined in Settings, serialized through generated contracts, and passed to both the inline editor config and Browser batch initial state. The `normalize_volume` preset step takes no parameters or field selections. The standalone Browser operation has its own field selector. Keep the Settings preset constructor, editor preset split button, Browser preset controls, and Python preset validation in sync when the preset schema changes.
- Inline editor modification-button behavior, quick-setting persistence rules, generated-file expectations, and known exceptions are documented in [`EDITOR_MODIFICATION_BUTTON_BEHAVIOR_RULES.md`](EDITOR_MODIFICATION_BUTTON_BEHAVIOR_RULES.md).
- Settings and Browser batch dialogs use `webview_shell.py` to embed initial state, generated bundle contents, and a shared uncaught-error reporter.
- Browser normalization uses `normalization_fields` for the checked-by-default picker. The `batch.start` payload carries explicit `field_selections` grouped by note type. Python rejects empty, duplicate, or unknown choices.
- Dialogue follows the existing Denoise split menu. `aqe:dialogue` selects the Bandit renderer. Settings, presets, triggers and Browser batch requests share the generated `dialogue` enum value. `aqe:voice-only` continues to select Spleeter.
- Browser batch operation progress and logging are Svelte/WebView content served by `browser_dialog.py`.

**WEB-RC4-1:** `EditorInitialState` groups the history, status, and pending intent restored at mount time. The injector keeps the existing JavaScript config keys so Python and the frontend share the same wire contract.

## Important WebView Gotchas

- Settings dialogs should render through Anki `AnkiWebView.stdHtml()` so Anki owns theme classes such as `html.night-mode`, `body.nightMode`, `data-bs-theme`, bundled webview CSS variables, and live theme updates. Settings Svelte styles should prefer Anki variables such as `--canvas`, `--canvas-elevated`, `--canvas-inset`, `--fg`, `--fg-subtle`, `--border`, and button variables.
- Inline editor toolbar icons use Lucide Svelte with `currentColor`, so buttons inherit Anki/editor foreground color in light and dark modes. Keep derived visual button state scoped to `.aqe-button-label` and `data-aqe-button-state` so icon DOM stays intact; behavioral state belongs in the typed editor state modules.
- Inline editor behavioral state must not be recovered from DOM `dataset` attributes. The HTML-audio transport owns playback lifecycle, identities, active media position, readiness, and transport resources; its field-store values are projections. Use `field-state-store.ts` for stopped/edit cursor plus graph/selection/source projection, `editor-control-state.ts` for busy/status/history state, `recording-state-store.ts` for recorder snapshot projection, and `visualizer-runtime-state.ts` for viewport/duration rendering state. Dataset writes belong in projection/sync helpers; dataset reads are limited to field ord, command, test-contract snapshots, and Anki DOM discovery such as source extraction.
- Live settings and editor tooltips should use `settings_ui/src/lib/AqeTooltip.svelte` plus `AqeTooltipProvider.svelte`, backed by Bits UI with zero open delay. Do not rely on native HTML `title` attributes or SVG `<title>` nodes for shipped tooltip behavior.
- Generated prosody SVG media must be self-contained. They are usually loaded as standalone image files, so use embedded light defaults plus `@media (prefers-color-scheme: dark)` rather than relying on card body classes.
- Scripts inserted via `innerHTML` do not execute.
- Functions used by inline handlers must be attached to `window`.
- JSON inserted into HTML must be escaped carefully; settings and Browser batch shells should go through `webview_shell.py` instead of hand-building script tags.
- Injected editor bundles can outlive one apparent editor render through scheduled scans and Anki field reloads. Dispose the old `window.__aqe*` runtime before replacing note field contents, and make dispose idempotent so repeated injections do not leave orphaned controls.
- The editable Anki field DOM is not a reliable source of truth during early note load. `editor_will_load_note` injection can run before `[sound:...]` markup is fully visible to WebEngine scans, so startup behavior that needs audio sources should pass note-derived data from Python and let later DOM scans refine it.
- Inline editor scans can also beat Svelte control mounting by a tick. Queue-based startup work should retry briefly when the target visualizer or controls are not mounted yet, instead of treating that field as absent.
- HTML audio playback observability has one canonical contract:
  [`docs/architecture/html-audio-observability.md`](docs/architecture/html-audio-observability.md).
  Link there instead of duplicating playback logging or invariant checklists in WebView docs.

## Inline Editor State And Effect Boundaries

- `html-audio-session-controller.ts` is the transport composition root and sole state writer. Direct `HTMLAudioElement` operations are restricted to `html-audio-session-audio-element.ts`; projections never call `play()`, `pause()`, `load()`, seek, or assign `src`.
- `practice/` contains pure once/repeat/chorusing/record-once reducers. `practice/runtime.ts` owns program timers and invokes public transport/recorder ports; it does not inspect DOM or bridge state. The controller emits accepted, identity-bearing transport failures to the active field program so failure cannot leave a program stuck in `playing`.
- `editor-command-coordinator.ts` stops and quiesces transport before a processing/source mutation is sent. The same boundary prevents record start while playback remains active.
- Recorder UI receives generated `RecorderSnapshot` values. Python's application-scoped recorder service owns native handles and finalized takes; typed commands target a field explicitly, and frontend practice accepts only the backend attempt ID it bound from current snapshots.
- `post-edit-playback.ts` is a bootstrap adapter, not a transport state. It applies a pending source delivery, waits for normal media readiness, starts the delivered `once` or `repeat` practice program (including its repeat pause), and returns one terminal receipt to end Python retry delivery.

The raw toolbar labels `aqe:play`, `aqe:play-recording`, and record/stop actions are frontend commands. They must not be added to the Python bridge registry merely because their UI identifiers use the `aqe:` namespace.
- Prefer stable `data-testid` attributes for settings controls that e2e tests must click. Text labels and Svelte structure are easier to disturb during UI polish than explicit test ids.

WEB-DEREVERB-1. The editor split menu, Browser batch form, settings, presets, and triggers share `DereverbFields.svelte`. The field store owns temporary editor values and saved-default promotion. The `aqe:dereverb` bridge command sends the same six parameters used by batch and preset requests. See [speech de-reverb](docs/de-reverb.md) for the contract and engine controls.

`DeclickFields.svelte` serves the editor, Settings, Browser, preset steps and triggers. The editor sends the four `declick_*` keys inside `overrides.declick` for `aqe:declick`. The shared `EffectSplitOptions.svelte` provides Run and Save as default for both Mouth De-click and De-reverb. Browser requests and saved steps put these keys directly in `parameters`.
