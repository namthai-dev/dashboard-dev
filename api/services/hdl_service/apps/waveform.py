from collections.abc import Iterator
from dataclasses import dataclass
from io import StringIO

from services.hdl_service.apps.errors import InvalidWaveform

_SUPPORTED_TYPES = frozenset({"wire", "reg", "logic", "integer"})
_METADATA_COMMANDS = frozenset({"$comment", "$date", "$version"})
_DUMP_COMMANDS = frozenset({"$dumpvars", "$dumpall", "$dumpon", "$dumpoff"})
_SCALAR_STARTS = frozenset("01xXzZ")
_VECTOR_CHARS = frozenset("01xz")
# Bounds the padding a single declaration can force on every change.
_MAX_WIDTH = 1024


@dataclass(frozen=True)
class WaveformSignal:
    """A declared VCD signal and the value changes recorded for it."""

    identifier: str
    name: str
    scope: str
    width: int
    changes: list[tuple[int, str]]


@dataclass(frozen=True)
class Waveform:
    """A VCD parse result bounded by the parser's signal and change caps."""

    timescale: str
    end_time: int
    truncated: bool
    signals: list[WaveformSignal]


def _tokens(text: str) -> Iterator[str]:
    """Yield whitespace-separated tokens one line at a time."""
    for line in StringIO(text):
        yield from line.split()


def _take_until_end(tokens: Iterator[str]) -> list[str]:
    """Return the tokens between the current command and its trailing $end."""
    parts: list[str] = []
    for token in tokens:
        if token == "$end":
            break
        parts.append(token)
    return parts


def _skip_until_end(tokens: Iterator[str]) -> None:
    """Discard tokens up to and including the next $end."""
    for token in tokens:
        if token == "$end":
            return


def _next_token(tokens: Iterator[str]) -> str:
    """Return the token following a vector or real value."""
    try:
        return next(tokens)
    except StopIteration:
        raise InvalidWaveform from None


def _signal(parts: list[str], scope: str) -> WaveformSignal | None:
    """Build a signal for a supported $var declaration, or None if unsupported."""
    kind, width_text, identifier = parts[0], parts[1], parts[2]
    if kind not in _SUPPORTED_TYPES or not width_text.isdigit():
        return None
    width = int(width_text)
    if width < 1 or width > _MAX_WIDTH:
        return None
    name = parts[3] if len(parts) >= 4 else identifier
    return WaveformSignal(
        identifier=identifier,
        name=name,
        scope=scope,
        width=width,
        changes=[],
    )


def _vector_value(raw: str) -> str:
    """Normalize a vector value, raising when it holds characters outside 01xz."""
    value = raw.lower()
    if not value or not _VECTOR_CHARS.issuperset(value):
        raise InvalidWaveform
    return value


def parse_vcd(data: bytes, *, max_signals: int, max_changes: int) -> Waveform:
    """Parse VCD bytes into signals and changes, bounded by the given caps."""
    tokens = _tokens(data.decode("utf-8", errors="replace"))
    timescale = ""
    scope: list[str] = []
    signals: list[WaveformSignal] = []
    tracked: dict[str, WaveformSignal] = {}
    ignored: set[str] = set()
    change_count = 0
    truncated = False
    end_time = 0
    current_time: int | None = None
    saw_enddefinitions = False

    for token in tokens:
        if token.startswith("$"):
            if token == "$timescale":
                timescale = " ".join(_take_until_end(tokens))
            elif token == "$scope":
                parts = _take_until_end(tokens)
                if len(parts) >= 2:
                    scope.append(parts[1])
            elif token == "$upscope":
                _skip_until_end(tokens)
                if scope:
                    scope.pop()
            elif token == "$var":
                parts = _take_until_end(tokens)
                if len(parts) >= 3:
                    identifier = parts[2]
                    signal = _signal(parts, ".".join(scope))
                    if signal is None:
                        ignored.add(identifier)
                        if parts[0] in _SUPPORTED_TYPES:
                            truncated = True
                    elif identifier not in tracked and identifier not in ignored:
                        if len(signals) >= max_signals:
                            truncated = True
                            ignored.add(identifier)
                        else:
                            tracked[identifier] = signal
                            signals.append(signal)
            elif token == "$enddefinitions":
                saw_enddefinitions = True
                _skip_until_end(tokens)
            elif token in _METADATA_COMMANDS or (
                token not in _DUMP_COMMANDS and token != "$end"
            ):
                _skip_until_end(tokens)
            continue

        if token.startswith("#"):
            try:
                current_time = int(token[1:])
            except ValueError:
                raise InvalidWaveform from None
            end_time = max(end_time, current_time)
            continue

        first = token[0]
        if first in _SCALAR_STARTS:
            identifier = token[1:]
            if current_time is None:
                raise InvalidWaveform
            signal = tracked.get(identifier)
            if signal is None:
                if identifier not in ignored:
                    raise InvalidWaveform
                continue
            if change_count >= max_changes:
                truncated = True
                continue
            signal.changes.append((current_time, first.lower()))
            change_count += 1
        elif first in "bB":
            identifier = _next_token(tokens)
            if current_time is None:
                raise InvalidWaveform
            value = _vector_value(token[1:])
            signal = tracked.get(identifier)
            if signal is None:
                if identifier not in ignored:
                    raise InvalidWaveform
                continue
            if change_count >= max_changes:
                truncated = True
                continue
            signal.changes.append((current_time, value.rjust(signal.width, "0")))
            change_count += 1
        elif first in "rR":
            identifier = _next_token(tokens)
            if current_time is None:
                raise InvalidWaveform
            if identifier not in tracked and identifier not in ignored:
                raise InvalidWaveform

    if not saw_enddefinitions:
        raise InvalidWaveform
    return Waveform(
        timescale=timescale,
        end_time=end_time,
        truncated=truncated,
        signals=signals,
    )
