import hashlib
import io
import posixpath
import shutil
import stat
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from services.synthesis_service.apps.ports import SynthesisStorage
from services.synthesis_service.domains.errors import (
    BundleIntegrityError,
    UnsafeArchive,
)

_SOURCE_PREFIX = "src/"
_RTL_PREFIX = "rtl/"
_SOURCE_SUFFIXES = (".v", ".sv")


@dataclass(frozen=True)
class BundleRef:
    """The storage location and integrity data for a deliverable bundle."""

    object_key: str
    sha256: str
    size_bytes: int


class UnsafeArchivePath(ValueError):
    """Raised when an archive member path is not a safe relative path."""


def safe_member_path(name: str) -> str:
    """Return an archive member's path when it is a safe relative path."""
    if not name or len(name) > 512:
        raise UnsafeArchivePath(name)
    if name.startswith("/") or "\\" in name or "\x00" in name:
        raise UnsafeArchivePath(name)
    if any(segment in ("", ".", "..") for segment in name.split("/")):
        raise UnsafeArchivePath(name)
    if posixpath.normpath(name) != name:
        raise UnsafeArchivePath(name)
    return name


def read_object(storage: SynthesisStorage, key: str) -> bytes:
    """Read a stored object, closing the stream afterwards."""
    stream: BinaryIO = storage.open(key)
    try:
        return stream.read()
    finally:
        stream.close()


def verify_bundle(data: bytes, ref: BundleRef) -> None:
    """Raise when downloaded bytes do not match the bundle's declared size and hash."""
    if len(data) != ref.size_bytes or hashlib.sha256(data).hexdigest() != ref.sha256:
        raise BundleIntegrityError("Deliverable bundle failed its SHA-256 check")


def extract_bundle(
    data: bytes, workdir: Path, max_uncompressed_bytes: int
) -> list[str]:
    """Extract a bundle into workdir and return its written file paths."""
    paths = []
    total = 0
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for member in archive.infolist():
            is_dir = member.filename.endswith("/")
            name = member.filename.rstrip("/") if is_dir else member.filename
            try:
                safe_member_path(name)
            except UnsafeArchivePath as error:
                raise UnsafeArchive("Unsafe archive path") from error
            if stat.S_ISLNK(member.external_attr >> 16):
                raise UnsafeArchive(f"Symlinks are not allowed: {name}")

            target = workdir / name
            if is_dir:
                target.mkdir(parents=True, exist_ok=True)
                continue

            total += member.file_size
            if total > max_uncompressed_bytes:
                raise BundleIntegrityError("Bundle expands beyond the size cap")
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(member) as source, target.open("wb") as sink:
                shutil.copyfileobj(source, sink)
            paths.append(name)
    return paths


def discover_rtl_sources(paths: list[str]) -> list[str]:
    """Return RTL Verilog sources relative to the extraction root.

    Tools run from the extraction root, so the returned paths keep the
    bundle's ``src/`` prefix when the archive stores files under it.
    """
    root = _SOURCE_PREFIX if any(path.startswith(_SOURCE_PREFIX) for path in paths) else ""
    sources = []
    for path in sorted(paths):
        if not path.startswith(root):
            continue
        relative = path[len(root) :]
        if relative.startswith(_RTL_PREFIX) and relative.endswith(_SOURCE_SUFFIXES):
            sources.append(path)
    return sources
