"""Compare visible SVG coordinates to a signal whose pitch edges are known."""

from __future__ import annotations

import itertools
from statistics import median

from tests.pitch_signal import EDGES

from e2e.helpers import wait_for_js

# Derive time from the rendered tick marks, never the transport's position.
_AXIS = """
  const svg = document.querySelector('.aqe-visualizer-svg');
  const ticks = [...svg.querySelectorAll('.aqe-x-tick')];
  const labels = [...svg.querySelectorAll('.aqe-x-label')].map(node =>
      parseFloat(node.textContent) * (node.textContent.includes('ms') ? 1 : 1000));
  const left = ticks[0].getBoundingClientRect().left;
  const width = ticks.at(-1).getBoundingClientRect().left - left;
  const timeAt = x => labels[0] + (x - left) / width * (labels.at(-1) - labels[0]);
"""


def rendered_edges(editor) -> list[float]:
    """Locate pitch step midpoints using actual SVG transforms and axis labels."""
    points = wait_for_js(editor.web, """(() => {
    """ + _AXIS + """
      const points = [];
      for (const path of svg.querySelectorAll('.aqe-pitch-path')) {
        const m = path.getScreenCTM();
        for (const match of path.getAttribute('d').matchAll(/[ML] ([-.0-9]+) ([-.0-9]+)/g)) {
          const point = new DOMPoint(+match[1], +match[2]).matrixTransform(m);
          points.push([timeAt(point.x), point.y]);
        }
      }
      return points;
    })()""")
    assert points
    heights = sorted(y for _, y in points)
    middle = (heights[len(heights) // 4] + heights[3 * len(heights) // 4]) / 2
    return [(a + b) / 2 for (a, y), (b, z) in itertools.pairwise(points) if (y < middle) != (z < middle)]


def trace_cursor(editor) -> None:
    """Sample visible cursor pixels and both Web Audio clocks in the same frame."""
    wait_for_js(editor.web, """(() => {
      const probe = window.__aqeAudibleCapture;
      window.__pitchFrames = [];
      function tick() {
        if (probe.finished) return;
    """ + _AXIS + """
        const line = document.querySelector('.aqe-css-cursor-line');
        const bounds = line?.getBoundingClientRect();
        if (bounds?.height && probe.context.state === 'running') {
          const timestamp = probe.context.getOutputTimestamp?.();
          const now = performance.now();
          const output = timestamp?.performanceTime > 0
            ? timestamp.contextTime * 1000 + now - timestamp.performanceTime : null;
          window.__pitchFrames.push([timeAt(bounds.left + bounds.width / 2),
              probe.context.currentTime * 1000, output, now, probe.audio.currentTime * 1000]);
        }
        requestAnimationFrame(tick);
      }
      requestAnimationFrame(tick);
      return true;
    })()""")


def analyze_pitch_capture(capture: dict, frames: list, *, start: int = 0, passes: int = 1) -> dict:
    """Detect rising zero crossings independently of Praat, the DOM and the media clock."""
    assert capture["backend"] == "worklet", "Frame-indexed worklet required for synchronization"
    rate = capture["sampleRate"]
    samples = capture["samples"]
    step = round(rate * 0.01)
    observed = []
    prior = None
    for i in range(2 * step, len(samples) - 2 * step, step):
        window = samples[i - 2 * step:i + 2 * step]
        if min(max(window[:step]), max(window[-step:])) < 0.08:
            prior = None
            continue
        crossings = sum(a <= 0 < b for a, b in itertools.pairwise(window))
        high = crossings >= 9
        if prior is not None and high != prior:
            observed.append(1000 * (capture["firstFrame"] + i) / rate)
        prior = high
    expected = [edge for edge in EDGES if edge > start] * passes
    assert len(observed) == len(expected), (observed, expected)
    assert all(0 < b - a < 2000 for a, b in itertools.pairwise(observed))
    errors = []
    output_errors = []
    cursor_minus_media = []
    for at, edge in zip(observed, expected, strict=True):
        closest = min(frames, key=lambda frame: abs(frame[1] - at))
        assert abs(closest[1] - at) <= 50, (at, closest)
        errors.append(closest[0] - edge)
        # Diagnostic only. The pass criteria still compare visible pixels to PCM.
        cursor_minus_media.append(closest[0] - closest[4])
        timed = [f for f in frames if f[2] is not None]
        if timed:
            output = min(timed, key=lambda frame: abs(frame[2] - at))
            if abs(output[2] - at) <= 50:
                output_errors.append(output[0] - edge)
    return {"audioEdgesMs": observed, "errorsMs": errors, "outputErrorsMs": output_errors,
            "cursorMinusMediaMs": cursor_minus_media,
            "medianMs": median(errors), "worstMs": max(map(abs, errors)), "driftMs": errors[-1] - errors[0]}
