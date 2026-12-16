import { describe, expect, it } from "vitest";
import { reduceRepeatProgram, startRepeatProgram } from "../src/editor-inline/practice/repeat.js";
import type { PracticePlaybackPass } from "../src/editor-inline/practice/model.js";

const pass: PracticePlaybackPass = {
  startMs: 200, endMs: 700, resetCursorMs: 200, loop: false, ord: 0, regionMode: "selection", source: "user",
};
const actions = [
  "WaitElapsed", "PassCompleted", "PauseRequested", "ResumeRequested", "RepeatDisabled",
  "Cancelled", "SourceChanged", "SelectionChanged", "Stopped",
] as const;
type Action = typeof actions[number];

function checkSequence(path: Action[], gap: number): void {
  let state = startRepeatProgram(pass, gap, null).state;
  let active = true;
  let paused = false;
  let waiting = false;
  let enabled = true;
  let passes = 0;
  for (const type of path) {
    let expected = "";
    if (active) {
      if (type === "RepeatDisabled") {
        enabled = false;
        if (waiting) active = false;
      } else if (type === "PauseRequested") {
        paused = true;
        waiting = false;
      } else if (type === "ResumeRequested") {
        if (paused) expected = "Play";
        paused = false;
      } else if (type === "PassCompleted") {
        if (!paused && !waiting) {
          passes++;
          active = enabled;
          waiting = active && gap > 0;
          expected = waiting ? "Wait" : "Play";
        }
      } else if (type === "WaitElapsed") {
        if (waiting) expected = "Play";
        waiting = false;
      } else {
        active = false;
      }
      if (!active) expected = "Complete";
    }
    const transition = reduceRepeatProgram(state, { type });
    state = transition.state;
    const commands = transition.commands.map(c => c.type).join(",");
    if (commands !== expected || state.completedPasses !== passes) {
      throw Error(JSON.stringify({ gap, path, expected, commands, passes, state }));
    }
  }
}

describe("unlimited repeat", () => {
  it.each([0, 200])("matches a timer model with a %i ms gap, shortest sequences first", gap => {
    let paths: Action[][] = [[]];
    for (let depth = 1; depth <= 4; depth++) {
      paths = paths.flatMap(path => actions.map(action => [...path, action]));
      for (const path of paths) checkSequence(path, gap);
    }
    expect(paths).toHaveLength(actions.length ** 4);
  });
});
