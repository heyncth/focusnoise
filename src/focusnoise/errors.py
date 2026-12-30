class FocusNoiseError(Exception):
    """Base error for expected focusnoise failures."""


class UnsupportedFormatError(FocusNoiseError):
    """Input audio format is unsupported, corrupt, or truncated."""


class InvalidSelectionError(FocusNoiseError):
    """Audio selection cannot be normalized to a valid range."""
