"""Shared exception types for Anki Audio Quick Editor."""


class AudioQuickEditorError(Exception):
    """Base exception for add-on failures that can be shown to users."""


class SettingsCommandError(AudioQuickEditorError):
    """Raised when a settings webview bridge command cannot be dispatched."""


class MissingFfmpegError(AudioQuickEditorError):
    """Raised when ffmpeg or ffprobe cannot be found."""


class MissingDeepFilterError(AudioQuickEditorError):
    """Raised when DeepFilterNet's deep-filter executable cannot be found."""


class MissingRnnoiseError(AudioQuickEditorError):
    """Raised when the bundled RNNoise runtime cannot be found or is incomplete."""


class MissingDpdfnetError(AudioQuickEditorError):
    """Raised when the bundled DPDFNet runtime cannot be found or is incomplete."""


class MissingSpleeterError(AudioQuickEditorError):
    """Raised when the bundled Sherpa Spleeter runtime cannot be found."""


class MissingSileroVadError(AudioQuickEditorError):
    """Raised when the bundled Silero VAD runtime cannot be found."""


class MissingMediaError(AudioQuickEditorError):
    """Raised when a referenced Anki media file does not exist."""


class UnsupportedAudioError(AudioQuickEditorError):
    """Raised when a field references an unsupported audio file."""


class InvalidEditStateError(AudioQuickEditorError):
    """Raised when requested edit settings cannot produce playable audio."""


class AudioProcessingError(AudioQuickEditorError):
    """Raised when ffmpeg fails to render a preview or final file."""


class AudioAlreadyCompactError(AudioProcessingError):
    """Raised when a size reduction pass cannot make a smaller audio file."""


class NoSpeechDetectedError(AudioProcessingError):
    """Stop the edit when a detector or separator leaves no speech to keep."""

    def __init__(
        self,
        message: str = "Shorten Pauses would remove the entire clip. The audio was left unchanged.",
    ) -> None:
        super().__init__(message)
