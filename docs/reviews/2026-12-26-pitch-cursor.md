# Pitch cursor timing in Anki

The cursor could move ahead of the audio. The pitch curve itself was in the right place. We reproduced the problem on macOS arm64 with Anki 25.9.4, Qt 6.9.1 and Qt WebEngine 6.8.2.

## Evidence

The test plays a WAV with four known pitch changes. It locates the changes in the captured WebView audio and reads the cursor position from the screen coordinates of the graph and its tick labels. We added the HTML media position to the same trace for diagnosis. The audio measurements remain independent of that position.

These values come from one failing run before the fix. Each row uses the animation frame nearest to the detected pitch change. All times are in milliseconds.

| Audio change | Frame on audio clock | Media position | Visible cursor | Cursor minus media |
| ---: | ---: | ---: | ---: | ---: |
| 500 | 501.3 | 501.3 | 560.6 | +59.3 |
| 1210 | 1200.0 | 1197.7 | 1254.4 | +56.7 |
| 1750 | 1749.3 | 1747.5 | 1802.9 | +55.4 |
| 2560 | 2570.7 | 2568.9 | 2627.6 | +58.7 |

During startup the media position stayed near 5 ms while the cursor advanced to 63 ms. Zoom happened after the first pitch change. It could not explain the initial lead.

## Cause and fix

The player used the larger of elapsed wall time and media position for the cursor. A delay at startup or during decoding let the wall clock get ahead. Once both clocks ran at the same speed again, the lead persisted. The earlier unit test even expected the cursor to reach the end while the audio was stuck at 400 ms.

[Cursor progress](../../settings_ui/src/editor-inline/html-audio-session-progress.ts) now follows media position within the current pass. Animation frames still control when the editor redraws. The change leaves playback, seeking and repeat boundaries alone.

## Reproduction

```sh
python3 scripts/dev.py test-e2e e2e/test_editor_audible_pitch.py
```

The [stall case](../../e2e/test_editor_audible_pitch.py) sets the real media element's playback rate to zero for 200 ms before the first pitch change. It checks that media time held still, restores normal speed and measures all four pitch changes. This exercises the clock mismatch without requiring a slow machine.

| Case | Median before | Median after | Worst absolute error after |
| --- | ---: | ---: | ---: |
| Full playback with zoom | +57.5 ms | −15.3 ms | 27.3 ms |
| Controlled stall | +294.7 ms | −7.1 ms | 15.8 ms |

The table uses the first focused runs. Positive means the cursor led the audio. The limits remain 45 ms for the absolute median and 80 ms for any single change. A control shifts the recorded positions by 100 ms in either direction to check that the test detects offsets.

## Measurement limits

Animation frames can sample the previous cursor paint. The pitch detector also advances in 10 ms steps. These effects matter when interpreting small errors. They cannot explain the large lead measured against the media element in the same frame. The recorder may change startup timing, so this experiment cannot establish how often an ordinary session will show the problem. It does not measure physical speaker latency.

## Repeatability

Three more runs of the pitch module passed all 15 cases. The fifth case in each run checks graph scaling after a speed change and undo. These four cases compare the visible cursor to audio.

| Scenario | Run 1 median | Run 2 median | Run 3 median | Largest absolute error |
| --- | ---: | ---: | ---: | ---: |
| Full playback with zoom | −17.7 ms | −13.3 ms | −15.5 ms | 32.3 ms |
| Seek | −12.2 ms | −14.8 ms | −17.8 ms | 39.8 ms |
| Repeat | −17.5 ms | −18.3 ms | −12.3 ms | 30.2 ms |
| Controlled stall | −22.5 ms | −14.3 ms | −16.5 ms | 30.7 ms |

Two older tests assumed the cursor would advance while a fake player stayed still. The drag test now checks that progress holds at 750 ms until the media moves to 850 ms. The hidden repeat test holds the player at 250 ms, checks that progress stays there and confirms that the ended event starts another pass.

## Wider checks

All pitch cases passed in four full parallel runs after the fix. The last run passed 312 of 313 tests. The recorder rejected a repeat capture with one sequence error. Earlier runs also found a 4.14 s processing pause in the de-reverb case and a 10 ms transition in the paused seek case. Those three tests passed in isolation. Their causes remain open. No timing or capture integrity limits changed.

The quality command returned success, although its Qodana step timed out. The separate scan completed and flagged two existing lambda argument names in the pitch undo and Browser search tests. These are separate from cursor timing.

The investigation used the development checkout. The previously built 1.9.0rc5 archive is unchanged. Other operating systems remain unverified.
