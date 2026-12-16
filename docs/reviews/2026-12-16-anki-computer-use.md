# Manual Anki test — changing the selection during repeat

**Blocked before playback.** On 16 December 2026 I used Computer Use to open Browse in the installed Mac app. Anki crashed three times before I could open the audio editor. I did not run a test script, edit any notes or record any audio.

The intended check was to listen for a brief return to the old region after changing the selection while unlimited repeat was active. This can happen between UI observations. There are no playback or selection timestamps from this attempt.

## Timeline

Times use Zurich local time (CET, UTC+1). Crash times come from the macOS report’s capture time, rounded to milliseconds. The other times come from the Computer Use session. They are observations, not the exact moments Anki processed clicks.

| Time | Observation |
| --- | --- |
| 08:43:20.921 | Computer Use showed Anki’s main window on the existing profile. |
| 08:43:32.096 | First crash during the attempt to open Browse through its accessibility link. |
| 08:43:39.994 | Anki showed the Checking dialog. |
| 08:43:43.677 | The main window was visible again. |
| 08:43:52.376 | Second crash during the Browse keyboard shortcut attempt. |
| 08:43:58.927 | The Checking dialog appeared again. |
| 08:44:16.514 | A mouse click on the visible Browse control returned a window lookup error. |
| 08:44:22.189 | Third crash during the keyboard retry. |
| 08:45:01.530 | Anki was no longer running. |
| 08:45:43.885 | I reopened Anki through Finder without querying its accessibility tree. |
| 08:46:01 | The Anki process was still running. I did not verify the collection or editor state. |

## Diagnostic evidence

All three reports show Anki **26.9.5**. The [automated desktop run](../plans/2026-12-16-audio-testing.md) used Anki **25.9.4**. Both the version and input method differ.

All three processes encountered `EXC_BAD_ACCESS` with `SIGSEGV`. The faulting stacks include Qt’s `libqcocoa.dylib` and AppKit’s `NSAccessibilityAttributeAccessorInfo getAttributeValue:forObject:`. This points to accessibility handling during the interaction. It does not establish whether the add-on contributed or whether an ordinary mouse click would reproduce the crash.

The local reports are in `~/Library/Logs/DiagnosticReports/`. The filenames use report creation times, which can differ from crash capture times.

- `Anki-2026-12-16-084341.ips`
- `Anki-2026-12-16-084353.ips`
- `Anki-2026-12-16-084422.ips`

For a follow-up, isolate the installed version in a disposable profile. Compare opening Browse with add-ons disabled and with only Audio Quick Editor enabled before testing repeat. Avoid repeated accessibility queries on the regular profile.
