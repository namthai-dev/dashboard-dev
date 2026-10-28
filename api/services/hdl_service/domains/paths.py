import re
from pathlib import PurePosixPath

from services.hdl_service.domains.entities import FileLanguage

MAX_PATH_LENGTH = 512
MAX_SEGMENTS = 10
MAX_SEGMENT_LENGTH = 100
MAX_IDENTIFIER_LENGTH = 200
RESERVED_ROOT_PATH = "project.yaml"

_SEGMENT_PATTERN = re.compile(r"[A-Za-z0-9._-]+")
_IDENTIFIER_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_$]*")

_EXTENSION_LANGUAGES = {
    ".v": FileLanguage.VERILOG,
    ".vh": FileLanguage.VERILOG,
    ".sv": FileLanguage.SYSTEMVERILOG,
    ".svh": FileLanguage.SYSTEMVERILOG,
    ".sdc": FileLanguage.SDC,
    ".tcl": FileLanguage.TCL,
    ".ys": FileLanguage.YOSYS,
    ".md": FileLanguage.MARKDOWN,
    ".f": FileLanguage.PLAIN,
}


class InvalidPath(ValueError):
    """Raised when a workspace path is not canonical."""


class UnsupportedExtension(InvalidPath):
    """Raised when a file path has no language-bearing extension."""


class InvalidIdentifier(ValueError):
    """Raised when an HDL identifier is malformed."""


def validate_path(path: str, max_length: int = MAX_PATH_LENGTH) -> str:
    """Return the path unchanged when it is a canonical workspace path."""
    if not path or len(path) > max_length:
        raise InvalidPath(path)
    if "\\" in path or "\x00" in path:
        raise InvalidPath(path)
    if path.startswith("/") or path.endswith("/"):
        raise InvalidPath(path)

    segments = path.split("/")
    if len(segments) > MAX_SEGMENTS:
        raise InvalidPath(path)
    for segment in segments:
        if not 1 <= len(segment) <= MAX_SEGMENT_LENGTH:
            raise InvalidPath(path)
        if segment in (".", "..") or not _SEGMENT_PATTERN.fullmatch(segment):
            raise InvalidPath(path)

    if path == RESERVED_ROOT_PATH or path.startswith(f"{RESERVED_ROOT_PATH}/"):
        raise InvalidPath(path)
    return path


def language_for_path(path: str) -> FileLanguage:
    """Return the language for a file path's extension, ignoring case."""
    suffix = PurePosixPath(path).suffix.lower()
    try:
        return _EXTENSION_LANGUAGES[suffix]
    except KeyError:
        raise UnsupportedExtension(path) from None


def validate_identifier(value: str) -> str:
    """Return the value unchanged when it is an HDL identifier."""
    if len(value) > MAX_IDENTIFIER_LENGTH or not _IDENTIFIER_PATTERN.fullmatch(value):
        raise InvalidIdentifier(value)
    return value
