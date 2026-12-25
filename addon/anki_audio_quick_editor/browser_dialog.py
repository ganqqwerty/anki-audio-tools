"""WebView dialog for Browser batch audio operations."""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .audio_operations import operation_label
from .batch_operations import BatchRunRequest, FieldGroup
from .browser_dialog_state import (
    batch_error_payload,
    batch_finish_payload,
    batch_progress_payload,
    build_batch_initial_state,
    request_from_batch_start_payload,
)
from .browser_report import BatchRunReport
from .error_codes import AQE_BATCH_INVALID_REQUEST, coded_error
from .external_links import open_trusted_external_url_from_payload
from .frontend_logs import handle_frontend_log_payload
from .i18n import active_context, format_message
from .webview_bridge import (
    WebviewBridgeCommand,
    decode_webview_bridge_command,
)
from .webview_shell import render_webview_content

if TYPE_CHECKING:
    from .audio_processing_presets import AudioProcessingPreset
    from .audio_state import AudioProcessingConfig

logger = logging.getLogger(__name__)

_BUNDLE_DIR = Path(__file__).parent / "templates" / "batch"
_BUNDLE_JS = _BUNDLE_DIR / "batch_bundle.js"
_BUNDLE_CSS = _BUNDLE_DIR / "batch_bundle.css"


class BatchOperationsDialog:
    """Small composed WebView dialog wrapper for batch audio operations."""

    def __init__(
        self,
        browser: Any,
        note_ids: list[int],
        groups: tuple[FieldGroup, ...],
        config: AudioProcessingConfig,
        run_batch_in_background: Callable[[Any, Any, list[int], BatchRunRequest], None],
        processing_presets: tuple[AudioProcessingPreset, ...] = (),
    ) -> None:
        from aqt.qt import QDialog, QVBoxLayout
        from aqt.webview import AnkiWebView

        self.browser = browser
        self.note_ids = note_ids
        self.groups = groups
        self.processing_presets = processing_presets
        self._i18n = active_context()
        self._messages = dict(self._i18n["messages"])
        self.cancel_event = threading.Event()
        self._run_batch_in_background = run_batch_in_background
        self._running = False
        self._finished = False
        self._cleaned_up = False
        self._log_lines: list[str] = []
        self._dialog = QDialog(browser)
        self._dialog.setWindowTitle(self.tr("batch.window_title"))
        self._dialog.setMinimumWidth(680)
        self._dialog.setMinimumHeight(520)
        self._connect_dialog_close_cleanup()

        layout = QVBoxLayout(self._dialog)
        layout.setContentsMargins(0, 0, 0, 0)

        self._webview = AnkiWebView(parent=self._dialog)
        self._webview.requiresCol = False
        self._webview.set_bridge_command(self._handle_bridge_command, self)
        body, head = _render_batch_content(
            build_batch_initial_state(
                note_count=len(note_ids),
                groups=groups,
                config=config,
                processing_presets=processing_presets,
            )
        )
        self._webview.stdHtml(body=body, head=head, context=self)
        layout.addWidget(self._webview)

    def tr(self, key: str, values: dict[str, object] | None = None) -> str:
        """Translate a batch dialog message."""
        return format_message(self._messages, key, values)

    def exec(self) -> Any:
        """Show the dialog modally."""
        return self._dialog.exec()

    def append_log(self, line: str) -> None:
        """Append a line to the copyable report."""
        self._log_lines.append(line)
        self._emit("onBatchLog", {"line": line})

    def update_progress(self, processed: int, total: int, current_audio: str, failures: int) -> None:
        """Update progress controls from the main thread."""
        audio = current_audio or self.tr("batch.no_audio")
        message = self.tr(
            "batch.progress",
            {"processed": processed, "total": total, "audio": audio, "failures": failures},
        )
        self._emit(
            "onBatchProgress",
            batch_progress_payload(
                processed=processed,
                total=total,
                current_audio=current_audio,
                failures=failures,
                message=message,
            ),
        )

    def finish_with_report(self, report: BatchRunReport) -> None:
        """Switch the dialog into final report mode."""
        self._running = False
        self._finished = True
        self.append_log(report.summary)
        self._emit("onBatchFinish", batch_finish_payload(report))

    def finish_with_error(
        self,
        message: str,
        *,
        recoverable: bool = False,
        user_error: dict[str, str] | None = None,
    ) -> None:
        """Show an unexpected batch-level failure."""
        self._running = False
        self._finished = not recoverable
        display_error = user_error or coded_error(AQE_BATCH_INVALID_REQUEST, message)
        logger.error(
            "batch dialog displayed error: %s | recoverable=%s",
            _display_error_log_text(display_error),
            recoverable,
        )
        self.append_log(message)
        self._emit(
            "onBatchError",
            batch_error_payload(message, recoverable=recoverable, user_error=display_error),
        )

    def _emit(self, callback: str, payload: dict[str, Any]) -> None:
        self._webview.eval(f"window.{callback}({json.dumps(payload)})")

    def _handle_bridge_command(self, cmd: str) -> bool:
        try:
            command = decode_webview_bridge_command(cmd)
        except ValueError as exc:
            logger.warning("invalid batch bridge command: %s", exc)
            return False

        if command.name == "batch.start":
            self._handle_batch_start(command)
            return True
        if command.name == "batch.cancel":
            self._cancel_or_close()
            return True
        if command.name == "batch.close":
            self._close_dialog()
            return True
        if command.name == "batch.copy_log":
            _clipboard_set_text("\n".join(self._log_lines))
            return True
        if command.name == "frontend.log":
            _handle_frontend_log(command.payload)
            return True
        if command.name == "webview.open_url":
            open_trusted_external_url_from_payload(command.payload, logger=logger)
            return True
        return False

    def _handle_batch_start(self, command: WebviewBridgeCommand) -> None:
        if self._running:
            return
        try:
            request = request_from_batch_start_payload(command.payload, self.processing_presets, self.groups)
        except (AssertionError, TypeError) as exc:
            message = self.tr("batch.failed", {"error": "Invalid batch request"})
            self.finish_with_error(
                message,
                user_error=coded_error(AQE_BATCH_INVALID_REQUEST, message),
            )
            logger.warning("invalid batch start payload: %s", exc)
            return
        except ValueError as exc:
            message = str(exc)
            self.finish_with_error(
                message,
                recoverable=True,
                user_error=coded_error(AQE_BATCH_INVALID_REQUEST, message),
            )
            return

        self._running = True
        self._finished = False
        self._log_lines.clear()
        operation = str(getattr(request, "operation", "") or "")
        operation_name = operation_label(operation, self._messages) if operation else ""
        self._emit(
            "onBatchProgress",
            batch_progress_payload(
                processed=0,
                total=len(self.note_ids),
                current_audio="",
                failures=0,
                message=self.tr("batch.starting", {"operation": operation_name}),
            ),
        )
        self._run_batch_in_background(self.browser, self, self.note_ids, request)


    def _cancel_or_close(self) -> None:
        if self._running:
            self.cancel_event.set()
            self.append_log(self.tr("batch.cancel_requested"))
            return
        self._dialog.reject()

    def _close_dialog(self) -> None:
        self._cancel_running(mark_not_running=True)
        self._dialog.reject()

    def _connect_dialog_close_cleanup(self) -> None:
        finished = getattr(self._dialog, "finished", None)
        connect = getattr(finished, "connect", None)
        if callable(connect):
            connect(lambda _result: self._cleanup_dialog())

    def _cleanup_dialog(self) -> None:
        if self._cleaned_up:
            return
        self._cleaned_up = True
        self._cancel_running(mark_not_running=True)
        self._webview.cleanup()

    def _cancel_running(self, *, mark_not_running: bool = False) -> bool:
        if not self._running:
            return False
        self.cancel_event.set()
        self.append_log(self.tr("batch.cancel_requested"))
        if mark_not_running:
            self._running = False
        return True


def _render_batch_content(initial_state: dict[str, Any]) -> tuple[str, str]:
    """Render batch webview body/head fragments for Anki's themed HTML shell."""
    return render_webview_content(
        initial_state_name="__AQE_BATCH_INITIAL_STATE__",
        initial_state=initial_state,
        bundle_js=_BUNDLE_JS,
        bundle_css=_BUNDLE_CSS,
        scope="batch",
    )


def _clipboard_set_text(text: str) -> None:
    from aqt.qt import QApplication

    clipboard = QApplication.clipboard()
    if clipboard is not None:
        clipboard.setText(text)


def _display_error_log_text(error: dict[str, str]) -> str:
    code = error.get("code", "")
    message = error.get("message", "")
    details = error.get("details", "")
    rendered = f"{code}: {message}" if code else message
    if details:
        return f"{rendered} | details={details}"
    return rendered


def _handle_frontend_log(raw_payload: Any) -> None:
    handle_frontend_log_payload(
        raw_payload,
        logger=logger,
        default_scope="batch",
        boundary="batch.frontend",
        log_prefix="batch frontend",
        invalid_label="batch frontend_log",
    )
