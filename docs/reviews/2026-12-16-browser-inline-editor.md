# Audio Quick Editor in Anki Browse

The tests open Anki Browse in a temporary profile and put the editor on the right. Qt sends mouse and keyboard events to the card table. The tests use no macOS accessibility calls. They do not cover the separate crash in [the manual test](2026-12-16-anki-computer-use.md).

## What a pass means

[Card navigation tests](../../e2e/test_browser_inline_editor.py) compare the selected card with the editor card and note. They check the graph filename, audio element source and duration. They also check that a mouse click at the centre of Play would hit that button. Two files of different lengths help catch a stale graph.

[Audio and edit tests](../../e2e/test_browser_inline_playback.py) check WebView audio samples and saved media. The repeat test keeps the original audio element connected to the recorder after the card changes. Otherwise the recorder itself could silence an old player and hide a bug.

- The source lasts 650 ms. The pause between passes lasts 500 ms. One case switches 230–340 ms into the second pass. The other switches during the following pause. Both require at least 1.8 seconds of silence and reject a third start.
- A completed edit must save a new file with a measured 6 dB drop, within 0.3 dB. The original bytes and the other note must stay intact.
- If the user switches before rendering finishes, the add-on must discard that result. The test holds the renderer until the other card appears and checks both saved notes and generated media.

The rapid navigation test holds the first analysis while it clicks 20 distinct cards. It releases the old result only after the final graph appears. The resize test changes the Qt splitter sizes directly. These tests check the WebView and its audio stream. They cannot measure speaker latency or reproduce a physical mouse drag outside the window.

## Reproduce

```sh
python3 scripts/dev.py --verbose test-e2e e2e/test_browser_inline_editor.py e2e/test_browser_inline_playback.py
```

## Local results on 16 December 2026

All 14 cases passed on macOS with Anki 25.9.4 and Python 3.13.5. The two pytest runs took 15.05 s and 18.22 s. The table shows test body times without setup or teardown. These times describe one run and do not set performance targets.

| Case | Seconds |
| --- | ---: |
| Open the graph in the right pane with a mouse click | 0.80 |
| Switch sources and return | 1.22 |
| Switch to a note without audio and back to audio | 0.97 |
| Click 20 cards while analysis runs | 1.47 |
| Switch during the second pass | 6.23 |
| Switch in the second pause | 8.30 |
| Select two cards and return to one | 0.87 |
| Narrow the editor and restore its width | 1.64 |
| Move down and up with arrow keys | 1.03 |
| Sort, filter to one note and restore both | 1.33 |
| Close and reopen Browse three times | 2.64 |
| Switch after the edit completes | 1.31 |
| Switch during rendering | 1.40 |
| Switch between sibling cards | 0.82 |

The following times come from the WebView session log in Zurich time (CET). They show when the Python bridge logged events. The separate PCM checks confirm the audio sequence. These timestamps cannot measure the exact click time or the moment sound reached the speakers.

| Event | Switch in pause | Switch during playback |
| --- | --- | --- |
| First play promise resolved | 09:09:23.192 | 09:09:32.840 |
| First pass reached its end | 09:09:23.857 | 09:09:33.532 |
| Second play promise resolved | 09:09:24.351 | 09:09:34.030 |
| Second pass reached its end | 09:09:25.008 | Stopped early |
| Old source cleared | 09:09:25.127 | 09:09:34.379 |
| New source configured | 09:09:25.141 | 09:09:34.404 |

The [desktop workflow](../../.github/workflows/audio-desktop.yml) includes both modules. This local run gives no result for Windows, Linux or the separate Anki 26.9.5 installation.

## Intermittent recording failure outside Browse

During the full parallel run with seed `316520036`, all 14 Browse cases passed. The existing [volume change during repeat test](../../e2e/test_editor_audible_playback_interactions_workflow.py#L159) failed before it could compare the captured audio with the expected sequence. The full quality checks ran at the same time.

The worklet reported 128 frames without an input channel at 48 kHz (2.67 ms), zero dropped frames and zero sequence errors. It also reported a repeated timestamp at frame 30336. The report does not locate the missing input block, so we cannot tell if those observations refer to the same instant. We cannot infer an audible dropout from this capture.

The case passed three isolated runs with the same seed. A full rerun with that seed passed all 312 tests with no skips. Keep the missing-input check strict. If this recurs, record the exact frame of each missing input block and the audio element changes on the same clock. That would help distinguish a gap in the recorder connection from a problem in the player.

```sh
DEV_E2E_RANDOM_SEED=316520036 python3 scripts/dev.py test-e2e-parallel 'e2e/test_editor_audible_playback_interactions_workflow.py::test_audible_transform_during_repeat_stops_old_audio_and_autoplays_new_source[aqe:volume-down-overrides0]'
```
