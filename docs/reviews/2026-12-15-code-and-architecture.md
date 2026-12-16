# Code and architecture review · 15 December 2026

**Investigate the failing learner playback test first.** It failed both in the full suite and alone. The first player change I would make is to separate the display clock from the resume position. A small experiment with the production TypeScript showed how a stall can make resume skip 600 ms. The next priority is to measure selection endings when Qt delays drawing. Both issues can survive a green test suite.

I would keep the current architecture. The strongest parts are the split between practice and playback, the checks for stale events, and the tests that examine actual audio samples. The weakest parts are how the player mixes two clocks, how much platform behavior the tests assume, and how long native work can occupy Anki’s collection worker.

This is a focused review of the working tree based on `bd6f6445`, including the local batch normalization changes. I traced editor playback, the Qt bridge, batch writes, native commands, and release tests. I ran checks on Apple Silicon. I did not run Windows or Intel macOS. The links below point to the reviewed working tree.

## A failure in real Anki

**258 of 259 tests passed.** The [learner handoff test](../../e2e/test_editor_audible_learner_handoff_workflow.py#L81) failed in the parallel suite and again in isolation. The user plays a selection on repeat, then clicks Play Yours during the gap. The test expects the learner’s 800 ms recording followed by silence.

| What the analyzer found | Parallel run | Isolated run |
| --- | ---: | ---: |
| Target audio | 410 ms | 415 ms |
| Quiet gap | 120 ms | 120 ms |
| Low-confidence audio fragment | 10 ms | 10 ms |
| Uncertain transition | 10 ms | 10 ms |
| High-confidence learner audio | 790 ms | 790 ms |
| Final silence | 1,890 ms | 1,880 ms |

The [contract checker](../../settings_ui/tests/audible/fixtures/audible-contract.ts#L55) matched the 10 ms fragment to the entire learner recording and then expected silence during the 790 ms segment. Both captures ended in silence. Neither result proves that the old repeat restarted. The fixture copies the first 800 ms of the target file, so the two clips also share source material.

**Next test.** Save the failing PCM on the next run and replay it through [the segment classifier](../../settings_ui/tests/audible/support/audio-segments.ts#L32). Inspect the first 20 ms against the original waveform. The classifier checks immediate neighbors, and a transition separates the fragment from the main audio. Use a distinct time-coded learner fixture to tell the two sources apart. Include a control with a real extra 10 ms burst so a classifier fix cannot silently discard a playback defect. Keep the current tolerances until the cause is clear.

To reproduce the isolated failure from the repository root, run

```sh
DEV_E2E_RANDOM_SEED=1246949604 python3 scripts/dev.py test-e2e e2e/test_editor_audible_learner_handoff_workflow.py::test_audible_play_yours_cancels_target_repeat_gap
```

## What to keep

- **Keep timing decisions inside the WebView.** Anki’s [bridge](../../WEBVIEW_AND_TEMPLATES.md) crosses from JavaScript to Python. The player already handles frame updates locally. Keep Python responsible for collection access, media generation, and native tools. A Python round trip for every seek or frame would add another queue to the timing path.
- **Keep practice separate from one playback pass.** The [practice controller](../../settings_ui/src/editor-inline/editor-practice-controller.ts#L119) owns repeat and wait policy. The [transport queue](../../settings_ui/src/editor-inline/html-audio-session-event-queue.ts#L35) checks identity again when it processes events and can interrupt effects. This matters when a note changes while a play promise is pending.
- **Keep the independent audio checks.** The [capture code](../../e2e/audible_audio_capture.py#L64) and [playback tests](../../e2e/test_editor_audible_playback_workflow.py#L89) check which part of a file the WebView emitted. A button can say “stopped” while audio still plays. These tests can catch that. They measure WebView samples, so device and speaker latency remain outside their scope.

## Highest priority

### Resume can skip audio after a stall

**Reproduced in production logic with a simulated media clock.** The [progress calculation](../../settings_ui/src/editor-inline/html-audio-session-progress.ts#L51) takes the larger of elapsed time and media time. The [frame callback](../../settings_ui/src/editor-inline/html-audio-session-resources.ts#L102) stores that value. The [reader](../../settings_ui/src/editor-inline/html-audio-session-reader.ts#L46) takes the larger value again. [Pause](../../settings_ui/src/editor-inline/playback-actions.ts#L73) saves it and [resume](../../settings_ui/src/editor-inline/html-audio-session-playback-transitions.ts#L117) seeks there.

| Step in the experiment | Result |
| --- | ---: |
| Play a selection from 2,000 to 3,000 ms | Start at 2,000 ms |
| Advance elapsed time by 800 ms while media advances by 200 ms | Media at 2,200 ms |
| Call `htmlAudioProgressDecision` and pass its progress to `HtmlAudioSessionReader.position` | 2,800 ms |
| Feed that position to the pause and resume transitions | `SeekAudio(2800)`, then `PlayAudio` |

The [existing stall test](../../settings_ui/tests/html-audio-session-progress.test.ts#L66) correctly prevents early completion. It also allows the display to reach the end while media is still playing. The problem starts when a command uses that display value. I did not reproduce the stall on a physical device.

**Test first.** Turn the table into a reader and transition test. Then add an audible Anki test that delays media delivery while frames continue, pauses, and resumes without moving the cursor. Match the last sample before the pause to the first after it. The [current pause test](../../e2e/test_editor_audible_playback_workflow.py#L361) deliberately moves the cursor, which hides this case.

**Change.** Use the active element’s measured time for commands once playback starts. Keep the last measured position for a missing element. Treat a pending seek separately so that a pause during startup preserves the requested start. Use interpolation only for drawing. Check learner playback and stop as well, since they share position reads.

### Selection endings depend on drawing frames

**Timing risk found in code.** The [frame callback](../../settings_ui/src/editor-inline/html-audio-session-resources.ts#L80) reads the clock, updates the cursor, scrolls the graph and then dispatches the boundary. The [native ended handler](../../settings_ui/src/editor-inline/html-audio-session-port-events.ts#L47) covers file end. It cannot enforce a selection ending halfway through a file. A late frame can let the next syllable play. A rendering exception can also prevent dispatch.

**Test first.** Extend the existing 2–3 second selection test. Delay only the player’s frame callback by 250 ms across the end, then repeat with a busy renderer and a minimized or obscured Anki window. Record frame gaps, media time at pause, last decoded source position and silence after stop. Use the existing [90 ms end tolerance](../../e2e/test_editor_audible_playback_workflow.py#L119) as the first comparison. Report each platform separately.

**Change.** Dispatch a due boundary before drawing. If the delayed-frame case fails, add one wake-up near the end of a selection. Check the same attempt and media clock, cancel on pause, seek, replacement and disposal, and allow only one completion. A JavaScript timer can also run late when the renderer blocks. If that case still fails, decide whether hidden windows should pause or whether short selections need audio-clock scheduling. Measure this before adding a second playback engine.

## Cross-platform playback

### The order of two failures changes the recovery action

**Reproduced in the reducer.** I passed two events to [the session machine](../../settings_ui/src/editor-inline/html-audio-session-machine.ts#L36) in both orders. Both runs began in `starting` for the same M4A file. The media event carried code 4 and HTTP 200.

| First event | Second event | Final reason | Convert to MP3 |
| --- | --- | --- | --- |
| PlayRejected | AudioError | audio_play_rejected | Unavailable |
| AudioError | PlayRejected | audio_error | Available |

The [play promise](../../settings_ui/src/editor-inline/html-audio-session-audio-element.ts#L177) can report rejection immediately. The [error handler](../../settings_ui/src/editor-inline/html-audio-session-audio-element.ts#L261) waits for a HEAD request without a local deadline. Once the state becomes failed, the machine ignores the later details. The [metadata timer](../../settings_ui/src/editor-inline/html-audio-session-machine.ts#L82) can also win during initial load. This experiment establishes order sensitivity. It does not establish how often a given Qt build delivers both events after metadata loads.

**Test first.** Cover both orders, a slow probe, a missing file, a blocked play gesture, and replacement with the same filename before the probe returns. Assert one failure report, one recovery action at most, and no changes to the replacement. Keep the [existing recovery rules](../architecture/html-audio-observability.md) for missing media and explicit conversion.

**Change.** Coordinate the error and rejection in the audio adapter. Preserve the rejection name. Bound the probe and cancel it on replacement or disposal. Allow details to refine a generic failure only for the same attempt, before a user claims recovery. Avoid delaying a normal play or stop.

### Run a small real-Anki suite on each release target

The [runtime lock](../../runtime_release.lock.json) lists Apple Silicon, Intel Mac and Windows x64. [CI](../../.github/workflows/quality.yml#L79) checks runtime lookup and installation on Windows and macOS. The real Anki job selects one macOS runner label. [Native archive acceptance](../../.github/workflows/release-native-validation.yml#L43) provides a separate layer of evidence. Ubuntu checks help with portable logic. They do not establish Linux desktop support.

Start with Windows x64 and an interactive desktop session. Run the same subset on both Mac architectures before release. Keep the full suite on the existing runner.

| Scenario | Evidence to collect |
| --- | --- |
| Open a note, play a WAV and seek in MP3 | Correct decoded position after a trusted click, including a filename with spaces, accents and a literal percent sign |
| Pause, resume, change selection during repeat, switch notes | Continuous source position across resume, silence from the old source and no duplicate pass |
| Try the same AAC fixture on each build | On a known capable build, verify decoded audio. On a known unsupported build, verify silence, explicit conversion, playback and undo. Test a missing route separately |
| Render while playing, then undo | The old audio stops, only the new file plays, and the original remains readable after undo |

The current [M4A test](../../e2e/test_editor_audible_playback_workflow.py#L198) waits for failure. Keep it on a known unsupported build. Establish a baseline for each new build using the same known-good file and real decoding. Flag changes in capability for review. Accepting either outcome on every run would hide regressions.

Record Anki, Qt, WebEngine, OS, CPU architecture, runtime pack, capture method and sample rate alongside the verdict. Include attempt ID, largest frame gap and command-to-first-sample time on failure. Keep per-frame logging out of the hot path.

## Python and native tools

### Limit the time a native process can hold the collection worker

The [batch runner](../../addon/anki_audio_quick_editor/browser_batch_runner.py#L114) uses Anki’s collection executor for the whole loop. Installed Anki 25.09 creates one worker for that executor in `aqt/taskman.py` lines 33–34 and selects it at lines 79–84. Other collection jobs can queue behind FFmpeg. This does not by itself freeze the Qt event loop.

The [normalization path](../../addon/anki_audio_quick_editor/batch_normalization.py#L62) runs analysis and sometimes a second render. It passes no timeout to the [command helper](../../addon/anki_audio_quick_editor/audio_external.py#L104). [Cancellation](../../addon/anki_audio_quick_editor/browser_batch_runner.py#L149) checks between notes, as the [design](../superpowers/specs/2026-12-15-batch-volume-normalization-design.md) asks. A hung command can prevent the current note from ever finishing.

**First change.** Test a stalled executable and a valid long clip. Use the existing timeout parameter with a budget based on the operation and media duration. Verify that the failed note stays unchanged, temporary files close on Windows, the next note can run and Cancel still stops between notes. Check [rendering](../../addon/anki_audio_quick_editor/audio_rendering.py#L291) and [duration probes](../../addon/anki_audio_quick_editor/audio_external.py#L42) for the same policy.

**Then measure queue delay.** If ordinary batches delay unrelated work, stage audio from immutable snapshots outside the collection worker. Keep collection reads, conflict checks, media writes and undo on the collection worker. Recheck the active collection and source fields before committing. Do not simply change `uses_collection` to false. The current task calls collection methods directly. Preserve the single undo step and test concurrent edits before splitting the job.

### Make partial media writes visible

The local [normalization code](../../addon/anki_audio_quick_editor/batch_normalization.py#L112) stages clips before saving them, which protects against a late render failure. It then saves each file before [the final conflict check](../../addon/anki_audio_quick_editor/browser_result_application.py#L49). If the second write fails or a field changed, the first file can remain unreferenced. The note stays intact.

Inject a failure on the second write and a conflict after staging. Check both the note and the media directory. Recheck fields just before the first write, retain the final guard, and report filenames already saved on failure. Avoid automatic deletion when Anki may have reused an existing file or undo still needs it.

## Maintenance after the playback fixes

- **Remove the second repeat policy if no caller needs it.** The [practice controller](../../settings_ui/src/editor-inline/editor-practice-controller.ts#L255) creates passes with `loop: false`. The [transport](../../settings_ui/src/editor-inline/html-audio-session-progress.ts#L60) still has a 40 ms early ending for some loop requests. A [unit test](../../settings_ui/tests/html-audio-session-progress.test.ts#L45) explicitly expects 960 ms for a 1,000 ms loop. Trace all entry points and cover full-file repeat with PCM before removing the branch. I found no evidence that ordinary practice clips the final 40 ms.
- **Reduce global dependency changes in Python.** [The facade](../../addon/anki_audio_quick_editor/audio_processor.py#L105) installs dependencies on calls such as [running a command](../../addon/anki_audio_quick_editor/audio_processor.py#L200). [The installer](../../addon/anki_audio_quick_editor/audio_processor_runtime.py#L15) assigns functions to several modules. [Rule 28](../../tests/test_architecture/test_rule28_audio_processor_facade_wiring.py) checks the number of construction sites. It cannot prove that two jobs are isolated. Start with one command runner. Pass the existing typed dependencies directly and test two interleaved jobs with different fake tools. Keep the public facade stable.
- **Apply source checks before updating the UI.** [Metadata handling](../../settings_ui/src/editor-inline/html-audio-session-port-events.ts#L61) can update field duration and draw a cursor before the queue accepts the source event. Test a delayed metadata callback after a field is reused. Move those updates to an effect of an accepted transition if the old event can change the new field.

## Verification

I ran individual `python3 scripts/dev.py` commands on macOS arm64 with Python 3.13.5. Installed packages reported aqt 25.9.4, PyQt6-Qt6 6.9.1 and PyQt6-WebEngine-Qt6 6.8.2.

| Checks | Result |
| --- | --- |
| `config-schema`, `contracts-check`, `i18n`, `test-anki-api` | Passed |
| `test`, `lint`, `typecheck`, `arch`, `architecture-report`, `file-lines` | Passed. The architecture report found 0 violations in 199 modules |
| `deadcode`, `security`, `deps`, `complexity` | Passed. No hand-written Python function or class reached Radon C or worse |
| `test-svelte` | Passed. Frontend coverage reached 94.24% of lines and 87.02% of branches |
| `coverage` | Passed all eight risk-tier floors. Python coverage reached 88.28% of statements and 72.54% of branches, or 85.44% combined |
| `test-e2e-parallel` | Failed. 258 passed, 1 failed, 0 skipped. The same test failed alone with `test-e2e` |

The highest-value missing tests cross module boundaries. For example, Python coverage reached every measured line and branch in `batch_normalization.py`. That cannot tell us whether a failed note leaves unused media. For small unit tests, cover [ffprobe launch failure](../../addon/anki_audio_quick_editor/audio_external.py#L76) and [unchanged versus missing fields](../../addon/anki_audio_quick_editor/browser_result_application.py#L101). I would leave the [main-thread progress callbacks](../../addon/anki_audio_quick_editor/browser_batch_runner.py#L56) to real Anki tests.

I ran the timing and event-order experiments in memory against production TypeScript. They are proposed regression cases, outside the automated suite. I did not run the aggregate `check` command, Qodana, Sonar or a release build.
