class VideoGeneratorError(Exception):
    """Expected failure: its message is meant to be shown to the user."""


class InvalidRequestError(VideoGeneratorError):
    pass


class ConfigurationError(VideoGeneratorError):
    pass


class AnimationError(VideoGeneratorError):
    pass


class NarrationError(VideoGeneratorError):
    pass


class SpeechError(VideoGeneratorError):
    pass


class RenderError(VideoGeneratorError):
    pass
