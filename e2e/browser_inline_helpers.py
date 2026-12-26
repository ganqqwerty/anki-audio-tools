"""Drive the card table and observe the real Browser's embedded editor."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import aqt
from anki.collection import SearchNode
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

from e2e.editor_graph_helpers import _visualizer_js
from e2e.editor_note_helpers import _configure_ffmpeg, _sound_filename
from e2e.helpers import generate_tone, wait_for_condition, wait_for_js_condition


def make_note(mw, filename=None, *, siblings=False):
    """Create a fresh note with one or two real cards."""
    model = mw.col.models.by_name("Basic (and reversed card)" if siblings else "Basic")
    note = mw.col.new_note(model)
    note["Front"] = "Browse " + uuid4().hex[:8] + (f" [sound:{filename}]" if filename else "")
    note["Back"] = "Back"
    mw.col.add_note(note, mw.col.decks.id("Default"))
    return note


def make_pair(mw, config, **options):
    """Use unequal lengths so that old graph results are detectable."""
    options.setdefault("show_graph_by_default", True)
    _configure_ffmpeg(mw, config, **options)
    root = Path(mw.col.media.dir())
    paths = [root / f"browse-{uuid4().hex[:10]}.wav" for _ in range(2)]
    for path, duration in zip(paths, (0.75, 1.65), strict=True):
        generate_tone(config, path, duration_s=duration)
    return tuple(make_note(mw, path.name) for path in paths)


@contextmanager
def browse(mw, *notes):
    """Open in card mode with the editor to the right. Exercise actual close callbacks."""
    search = (SearchNode(nids={"ids": [int(n.id) for n in notes]}),)
    browser = aqt.dialogs.open("Browser", mw, search=search)
    try:
        browser.resize(1340, 800)
        browser.show()
        splitter = browser.form.splitter
        splitter.setSizes([490, 720])
        card_ids = [card_id for note in notes for card_id in note.card_ids()]
        # The previous search can have the same row count while Browse reopens.
        wait_for_condition(
            lambda: browser.isVisible() and browser.table.len() == len(card_ids)
            and all(browser.form.tableView.model().get_card_row(cid) is not None for cid in card_ids),
            timeout=10, message=f"Expected cards {card_ids} in Browse",
        )
        assert splitter.orientation() == Qt.Orientation.Horizontal
        yield browser
    finally:
        closed = []
        browser.closeWithCallback(lambda: closed.append(True))
        wait_for_condition(lambda: bool(closed), timeout=10, message="Browser did not close")


def click_card(browser, card_id, modifier=Qt.KeyboardModifier.NoModifier):
    """Resolve the current row from the model and click its visible cell."""
    view = browser.form.tableView
    model = view.model()
    row = model.get_card_row(card_id)
    assert row is not None, card_id
    index = model.index(row, view.horizontalHeader().logicalIndex(0))
    view.scrollTo(index)
    rect = view.visualRect(index).intersected(view.viewport().rect())
    assert rect.isValid(), (row, rect)
    assert view.indexAt(rect.center()) == index
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, modifier, rect.center())


def wait_card(browser, card_id):
    """Verify the selected card, editor card and pane geometry independently."""
    editor = browser.editor
    wait_for_condition(
        lambda: browser.selected_cards() == [card_id] and browser.card is not None
        and browser.card.id == card_id and editor.note is not None
        and editor.note.id == browser.card.nid and editor.card is not None
        and editor.card.id == card_id and editor.web.isVisible(),
        timeout=6, message=f"Browser did not load card {card_id}",
    )
    assert editor.web.mapTo(browser, editor.web.rect().topLeft()).x() > browser.form.tableView.mapTo(
        browser, browser.form.tableView.rect().topLeft()
    ).x()


def wait_audio(browser, note, duration, *, card=0):
    """Require a fresh, visible, interactive toolbar and graph for this note."""
    wait_card(browser, note.card_ids()[card])
    filename = _sound_filename(note["Front"])
    web = browser.editor.web
    state = wait_for_js_condition(
        web, _visualizer_js(),
        lambda s: s and s["sourceFilename"] == filename and s["audioClockSrc"] == filename
        and s["hasTrack"] and not s["hidden"]
        and abs(s["durationMs"] - duration) < 80 and not s["busy"], timeout=10,
    )
    wait_for_js_condition(web, """(() => {
      const controls = document.querySelectorAll('.aqe-controls[data-aqe-field-ord="0"]');
      const buttons = document.querySelectorAll('[data-testid="aqe-button-0-play"]');
      if (controls.length !== 1 || buttons.length !== 1 || buttons[0].disabled) return false;
      const b = buttons[0], r = b.getBoundingClientRect();
      return r.width > 0 && r.height > 0 && b.contains(document.elementFromPoint(
        r.left + r.width / 2, r.top + r.height / 2));
    })()""", timeout=5)
    return state


def select_audio(browser, note, duration, *, card=0):
    """Click and wait for a playable card."""
    click_card(browser, note.card_ids()[card])
    return wait_audio(browser, note, duration, card=card)
