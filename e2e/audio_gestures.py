"""Trusted WebEngine input measured against the visible graph axis."""

from __future__ import annotations

import json

from aqt.qt import QPoint, Qt
from PyQt6.QtTest import QTest

from e2e.editor_note_helpers import _button_selector
from e2e.helpers import (
    run_js,
    trusted_pointer_to_selector,
    wait_for_js,
    wait_for_js_condition,
)


def click_visible(editor, selector: str) -> dict:
    """Require a visible hit and a browser-trusted click on the requested control."""
    quoted = json.dumps(selector)
    run_js(editor.web, f"document.querySelector({quoted})?.scrollIntoView({{block:'center'}})")
    wait_for_js_condition(editor.web, f"""
      (() => {{
        const node = document.querySelector({quoted});
        if (!node || node.disabled) return false;
        const rect = node.getBoundingClientRect();
        const hit = document.elementFromPoint(rect.left + rect.width/2, rect.top + rect.height/2);
        if (!hit || !node.contains(hit)) return false;
        window.__aqeClicked = false;
        node.addEventListener("click", e => {{
          const clock = document.querySelector('[data-testid="aqe-audio-clock-0"]');
          window.__aqeClicked = {{
            trusted: e.isTrusted, time: e.timeStamp, pass: window.__aqeRealAudioProbe?.playCalls,
            paused: clock?.paused, sourceMs: clock?.currentTime * 1000
          }};
        }}, {{capture:true, once:true}});
        return true;
      }})()
    """, timeout=5)
    trusted_pointer_to_selector(editor.web, selector, click=True)
    click = wait_for_js_condition(editor.web, "window.__aqeClicked", timeout=2)
    assert click["trusted"], click
    return click


def click_command(editor, command: str) -> dict:
    """Click a visible primary control."""
    return click_visible(editor, _button_selector(command))


def plot_gesture(editor, start: float, end: float | None = None, *, shift: bool = False) -> list[dict]:
    """Click or drag using axis tick positions independent of the player's coordinate helpers."""
    web = editor.web
    run_js(web, "document.querySelector('.aqe-visualizer-svg').scrollIntoView({block:'center'})")
    bounds = wait_for_js_condition(web, f"""
      (() => {{
        const svg = document.querySelector('.aqe-visualizer-svg');
        const ticks = [...svg.querySelectorAll('.aqe-x-tick')];
        if (ticks.length !== 3) return null;
        const left = ticks[0].getBoundingClientRect().left;
        const width = ticks[2].getBoundingClientRect().left - left;
        const y = svg.getBoundingClientRect().top + 40;
        const hit = document.elementFromPoint(left + width * {start}, y);
        if (!hit?.closest('.aqe-visualizer')) return null;
        window.__aqePointer = [];
        const save = e => {{
          window.__aqePointer.push({{type:e.type, trusted:e.isTrusted, buttons:e.buttons,
            id:e.pointerId, x:e.clientX, time:e.timeStamp, shift:e.shiftKey}});
          if (e.type === 'pointerup') {{
            for (const name of names) window.removeEventListener(name, save, true);
          }}
        }};
        const names = ['pointerdown','pointermove','pointerup'];
        for (const name of names) window.addEventListener(name, save, true);
        return [left, width, y];
      }})()
    """, timeout=5)
    left, width, y = bounds
    origin = QPoint(round(left + start * width), round(y))
    widget = web.childAt(origin) or web.focusProxy() or web

    def point(fraction: float) -> QPoint:
        pos = QPoint(round(left + width * fraction), round(y))
        return widget.mapFrom(web, pos) if widget is not web else pos

    modifier = Qt.KeyboardModifier.ShiftModifier if shift else Qt.KeyboardModifier.NoModifier
    button = Qt.MouseButton.LeftButton
    QTest.mousePress(widget, button, modifier, point(start))
    if end is not None:
        for step in range(1, 5):
            QTest.mouseMove(widget, point(start + (end - start) * step / 4))
            QTest.qWait(35)
    QTest.mouseRelease(widget, button, modifier, point(start if end is None else end))
    wait_for_js_condition(web, "window.__aqePointer.at(-1)?.type === 'pointerup'", timeout=2)
    events = wait_for_js(web, "window.__aqePointer")
    down = next(i for i, event in enumerate(events) if event["type"] == "pointerdown")
    events = events[down:]
    assert all(e["trusted"] and e["id"] == events[0]["id"] for e in events), events
    assert events[0]["shift"] == shift
    assert events[-1]["buttons"] == 0, events
    if end is not None:
        assert any(e["type"] == "pointermove" and e["buttons"] == 1 for e in events), events
        assert abs(events[-1]["x"] - left - width * end) <= 2, events
    return events
