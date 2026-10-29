import posixpath


class UnsafeArchivePath(ValueError):
    """Raised when an archive member path is not a safe relative path."""


def safe_member_path(name: str) -> str:
    """Return an archive member's path when it is a safe relative path.

    Rejects absolute paths, backslashes, NUL bytes, empty segments, and any
    ``.`` or ``..`` segment so extraction can never escape the work directory.
    """
    if not name or len(name) > 512:
        raise UnsafeArchivePath(name)
    if name.startswith("/") or "\\" in name or "\x00" in name:
        raise UnsafeArchivePath(name)
    if any(segment in ("", ".", "..") for segment in name.split("/")):
        raise UnsafeArchivePath(name)
    if posixpath.normpath(name) != name:
        raise UnsafeArchivePath(name)
    return name
