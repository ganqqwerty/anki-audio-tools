# Sonar review — 2026-11-28

SONAR-1. The release work reduced the original 168 findings. The final review separated code changes from analyzer false positives. The scan still checks all hand-maintained runtime and frontend code; pinned vendor code and generated output keep their existing exclusions.

| Finding | Review evidence | Action |
|---|---|---|
| 11 uses of `window` in batch and settings bootstrap | These names are shared global bridge callbacks, not browser-only DOM operations. | Use `globalThis` with typed global declarations. |
| 10 `DataclassInstance` return-type warnings | Each helper calls `dataclasses.replace` on the annotated dataclass. `replace` preserves its concrete class. Mypy and the parameter/processing tests verify these return values. | Mark these individual findings as false positives. |
| `list(SESSIONS.keys())` | The loop calls `dispose_editor_session`, which deletes entries from `SESSIONS`. The list is a required snapshot during mutation. | Mark the individual finding as a false positive. |
| `TypeVar` in the callback dependency builder | The system Python 3.9 development runner parses this module. PEP 695 syntax would break that parser even though Anki runs Python 3.13. | Mark the individual finding as a false positive. |
| Anki names `loadNote`, `focusTo`, `currentField` | `ReviewerEditorAdapter` implements the existing Anki editor interface. Renaming these members would break callers. | Mark the three individual findings as false positives. |
| AudioWorklet `process` always returns `true` | The probe must stay alive across silent processing gaps to capture the next playback source. Returning `false` can stop the worklet. | Mark the individual finding as a false positive. |
| Boolean argument in `playRepeatOptionsTitle` | This pure function maps repeat state to translated text. It does not select between side-effecting actions. | Mark the individual finding as a false positive. |
| Integration test entry file contains only imports | The entry file imports five behavior suites that register and run their Vitest tests. It is not an empty test suite. | Mark the individual finding as a false positive. |
| Regex after `Number.toFixed(2)` | The input is bounded numeric output. It cannot contain an unbounded attacker-supplied run of zeros. | Review the security hotspot as safe with the bounded-input evidence. |

SONAR-2. The new de-reverb default synchronization and trigger pause settings use focused helpers to keep cognitive complexity within the existing limit. The Sonar dashboard confirmed 100% of security hotspots reviewed. The review changed individual issue statuses and retained the rules for future code. The final scan result belongs in the release validation record.
