"""Real card selection and the Audio Quick Editor inside Anki Browse."""

import shutil
from pathlib import Path
from threading import Event

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest

from e2e.audio_gestures import click_visible
from e2e.browser_inline_helpers import (
    browse,
    click_card,
    make_note,
    make_pair,
    select_audio,
    wait_audio,
    wait_card,
)
from e2e.conftest import import_runtime_addon_module
from e2e.editor_graph_helpers import _visualizer_js
from e2e.editor_note_helpers import _sound_filename
from e2e.helpers import wait_for_condition, wait_for_js_condition

pytestmark = [pytest.mark.shared_desktop, pytest.mark.trusted_input]


@pytest.fixture
def pair(anki_mw, ffmpeg_config):
    return make_pair(anki_mw, ffmpeg_config)


def test_card_click_mounts_interactive_right_pane(anki_mw, ffmpeg_config):
    first, second = make_pair(anki_mw, ffmpeg_config, show_graph_by_default=False)
    with browse(anki_mw, first, second) as browser:
        for note in (first, second):
            click_card(browser, note.card_ids()[0])
            wait_card(browser, note.card_ids()[0])
        wait_for_js_condition(browser.editor.web, _visualizer_js(),
                              lambda s: s and not s["hasTrack"])
        click_visible(browser.editor, '[data-testid="aqe-button-0-graph"]')
        wait_audio(browser, second, 1650)


def test_switch_sources_and_return(anki_mw, pair):
    first, second = pair
    with browse(anki_mw, *pair) as browser:
        select_audio(browser, first, 750)
        select_audio(browser, second, 1650)
        select_audio(browser, first, 750)


def test_audio_to_plain_to_audio(anki_mw, pair):
    first, second = pair
    plain = make_note(anki_mw)
    with browse(anki_mw, first, plain, second) as browser:
        select_audio(browser, first, 750)
        click_card(browser, plain.card_ids()[0])
        wait_card(browser, plain.card_ids()[0])
        wait_for_js_condition(browser.editor.web, """!document.querySelector(
            '.aqe-controls, .aqe-visualizer, [data-testid="aqe-audio-clock-0"]')""")
        select_audio(browser, second, 1650)


def test_multiselect_hides_then_restores_editor(anki_mw, pair):
    first, second = pair
    with browse(anki_mw, *pair) as browser:
        select_audio(browser, first, 750)
        click_card(browser, second.card_ids()[0], Qt.KeyboardModifier.ShiftModifier)
        wait_for_condition(lambda: len(browser.selected_cards()) == 2 and not browser.editor.web.isVisible())
        select_audio(browser, second, 1650)


def test_keyboard_navigation(anki_mw, pair):
    with browse(anki_mw, *pair) as browser:
        view = browser.form.tableView
        rows = sorted(zip(pair, (750, 1650), strict=True),
                      key=lambda item: view.model().get_card_row(item[0].card_ids()[0]))
        select_audio(browser, *rows[0])
        QTest.keyClick(view, Qt.Key.Key_Down)
        wait_audio(browser, *rows[1])
        QTest.keyClick(view, Qt.Key.Key_Up)
        wait_audio(browser, *rows[0])


def test_switch_siblings_with_same_note(anki_mw, pair):
    note = make_note(anki_mw, _sound_filename(pair[0]["Front"]), siblings=True)
    assert len(note.card_ids()) == 2
    with browse(anki_mw, note) as browser:
        for card in (0, 1, 0):
            select_audio(browser, note, 750, card=card)


def test_close_and_reopen(anki_mw, pair):
    previous = None
    for _ in range(3):
        with browse(anki_mw, *pair) as browser:
            assert browser is not previous
            select_audio(browser, pair[0], 750)
            select_audio(browser, pair[1], 1650)
            previous = browser


def test_resize_right_pane(anki_mw, pair):
    with browse(anki_mw, *pair) as browser:
        select_audio(browser, pair[0], 750)
        splitter = browser.form.splitter
        web = browser.editor.web
        sizes = splitter.sizes()
        width = """(() => {
          const r = document.querySelector('.aqe-visualizer-svg')?.getBoundingClientRect();
          return r && r.left >= 0 && r.right <= innerWidth + 1 && r.width;
        })()"""
        wide = wait_for_js_condition(web, width, lambda w: w and w > 450)
        splitter.setSizes([sum(sizes)-360, 360])
        wait_for_js_condition(web, width, lambda w: w and 100 < w < wide - 100)
        wait_audio(browser, pair[0], 750)
        splitter.setSizes(sizes)
        wait_for_js_condition(web, width, lambda w: w and abs(w - wide) < 5)
        wait_audio(browser, pair[0], 750)


def test_search_sort_and_clear_filter(anki_mw, pair):
    first, second = pair
    with browse(anki_mw, *pair) as browser:
        select_audio(browser, first, 750)
        view = browser.form.tableView
        header = view.horizontalHeader()
        section = header.sortIndicatorSection()
        assert section >= 0
        row = view.model().get_card_row(first.card_ids()[0])
        pos = QPoint(header.sectionViewportPosition(section) + 10, header.height() // 2)
        assert header.logicalIndexAt(pos) == section
        QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=pos)
        wait_for_condition(lambda: view.model().get_card_row(first.card_ids()[0]) == 1-row)
        select_audio(browser, second, 1650)
        search = browser.form.searchEdit.lineEdit()
        for notes in ([first], pair):
            search.setText("nid:" + ",".join(str(n.id) for n in notes))
            QTest.keyClick(search, Qt.Key.Key_Return)
            wait_for_condition(lambda notes=notes: browser.table.len() == len(notes))
            if len(notes) == 1:
                wait_audio(browser, first, 750)
        select_audio(browser, second, 1650)


def test_twenty_rapid_clicks_during_analysis(anki_mw, pair, monkeypatch):
    root = Path(anki_mw.col.media.dir())
    first, second = pair
    blocked = _sound_filename(first["Front"])
    notes = []
    for i in range(20):
        src = root / _sound_filename(pair[i % 2]["Front"])
        dst = root / f"{src.stem}-{i}.wav"
        shutil.copyfile(src, dst)
        notes.append(make_note(anki_mw, dst.name))

    deps = import_runtime_addon_module(".editor_dependencies")
    analyze = deps.analyze_prosody_cached
    started, release, finished = Event(), Event(), Event()

    def slow_first(path, config):
        if Path(path).name != blocked:
            return analyze(path, config)
        started.set()
        assert release.wait(20)
        return analyze(path, config)

    callbacks = import_runtime_addon_module(".editor_callbacks")
    finish = callbacks._analysis_finished

    def observe_finish(editor, generation, field, track):
        finish(editor, generation, field, track)
        if track.source_filename == blocked:
            finished.set()

    monkeypatch.setattr(callbacks, "_analysis_finished", observe_finish)
    monkeypatch.setattr(deps, "analyze_prosody_cached", slow_first)
    with browse(anki_mw, first, second, *notes) as browser:
        try:
            click_card(browser, first.card_ids()[0])
            wait_for_condition(started.is_set, timeout=6)
            for note in notes:
                card = note.card_ids()[0]
                click_card(browser, card)
                QTest.qWait(25)
                assert browser.selected_cards() == [card]
            wait_audio(browser, notes[-1], 1650)
        finally:
            release.set()
        wait_for_condition(finished.is_set, timeout=6)
        wait_audio(browser, notes[-1], 1650)
