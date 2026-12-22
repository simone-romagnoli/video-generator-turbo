class VideoGeneratorError(Exception):
    """Expected failure: its message is meant to be shown to the user."""


class InvalidRequestError(VideoGeneratorError):
    pass


class ConfigurationError(VideoGeneratorError):
    pass


class ScriptError(VideoGeneratorError):
    pass


class SpeechError(VideoGeneratorError):
    pass


class ClipError(VideoGeneratorError):
    pass


class QuotaExceededError(ClipError):
    pass


class RenderError(VideoGeneratorError):
    pass
