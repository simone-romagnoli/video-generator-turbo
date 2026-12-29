class VideoGeneratorError(Exception):
    """Expected failure: its message is meant to be shown to the user."""


class InvalidRequestError(VideoGeneratorError):
    pass


class ConfigurationError(VideoGeneratorError):
    pass


class ProductionError(VideoGeneratorError):
    pass


class OutputError(VideoGeneratorError):
    pass


class UploadError(VideoGeneratorError):
    pass
