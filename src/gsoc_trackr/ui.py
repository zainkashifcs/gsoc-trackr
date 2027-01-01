"""Terminal presentation and the boundary for text quoted from external sources."""

from __future__ import annotations

import os
import re
import shutil
import sys
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import TextIO
from urllib.parse import urlsplit

# Control strings (OSC, DCS, SOS, PM, APC), CSI, and other escape sequences, including C1 forms.
_ESCAPE = re.compile(
    r"(?:\x1b[\]PX^_]|[\x90\x98\x9d-\x9f])[^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c|(?=\x1b)|$)"
    r"|(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]"
    r"|\x1b[ -/]*[0-~]"
)
_URL = re.compile(r"https?://[^\s<>\"⟦⟧]+")
_BADGES = {"[OK]": "32", "[WARN]": "33", "[BAN]": "31", "[UNK]": "2", "[verified free]": "32",
           "[unverified]": "33"}
_MARKS = re.compile("|".join(re.escape(mark) for mark in _BADGES))
_LABEL = re.compile(r"^(\s*)([A-Z][\w /-]{1,24}:)(?= )")
_DATA_SPAN = re.compile(r"(⟦data: [^⟦⟧]*⟧)")


def strip_controls(text: str) -> str:
    """Remove terminal escapes, bare carriage returns, and invisible controls."""
    normalized = _ESCAPE.sub("", text).replace("\r\n", "\n").replace("\r", "")
    return "".join(
        char for char in normalized
        if char in "\n\t" or unicodedata.category(char) not in {"Cc", "Cf", "Cs"}
    )


def one_line(text: str) -> str:
    return " ".join(strip_controls(text).split())


def sanitize_quote(text: str, max_len: int = 160) -> str:
    """Put an external excerpt on one line with delimiters it cannot close itself."""
    excerpt = one_line(text).replace("⟦", "[").replace("⟧", "]")
    if len(excerpt) > max_len:
        excerpt = excerpt[: max(0, max_len - 1)].rstrip() + ("…" if max_len else "")
    return f"⟦data: {excerpt}⟧"


def _cells(text: str) -> int:
    return sum(
        0 if unicodedata.category(c) in {"Mn", "Me"} else 2 if unicodedata.east_asian_width(c) in "WF" else 1
        for c in text
    )


def _pieces(word: str, width: int) -> Iterable[str]:
    if _URL.fullmatch(word):
        yield word
        return
    part, used = "", 0
    for char in word:
        size = _cells(char)
        if part and used + size > width:
            yield part
            part, used = "", 0
        part += char
        used += size
    if part:
        yield part


def _wrap(text: str, width: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        for piece in _pieces(word, width):
            if line and _cells(line) + 1 + _cells(piece) > width:
                lines.append(line)
                line = ""
            line = f"{line} {piece}" if line else piece
    return [*lines, line] if line or not lines else lines


def wrap_line(line: str, width: int) -> list[str]:
    if _cells(line) <= width:
        return [line]
    indent = " " * (len(line) - len(line.lstrip()))
    return [indent + part for part in _wrap(line, max(2, width - len(indent)))]


def format_table(
    headers: Sequence[str], rows: Iterable[Sequence[object]], width: int | None = None
) -> str:
    cells = [[one_line(str(c)) for c in row] for row in rows]
    widths = [max(_cells(h), *(_cells(r[i]) for r in cells)) if cells else _cells(h) for i, h in enumerate(headers)]
    available = width - 2 * (len(headers) - 1) if width is not None else sum(widths)
    minimums = [min(w, max(5, min(_cells(h), 12))) for w, h in zip(widths, headers, strict=True)]
    if available < sum(minimums) and width is not None:
        return "\n\n".join(
            "\n".join(line for h, value in zip(headers, row, strict=True) for line in wrap_line(f"{h}: {value}", width))
            for row in cells
        )
    while sum(widths) > available:
        column = max(range(len(widths)), key=lambda i: widths[i] - minimums[i])
        widths[column] -= 1
    lines = []
    for row in [headers, *cells]:
        wrapped = [_wrap(cell, max(2, col)) if _cells(cell) > col else [cell]
                   for cell, col in zip(row, widths, strict=True)]
        for i in range(max(map(len, wrapped))):
            parts = (column[i] if i < len(column) else "" for column in wrapped)
            lines.append("  ".join(part + " " * (col - _cells(part))
                                    for part, col in zip(parts, widths, strict=True)).rstrip())
    return "\n".join(lines)


def _style(text: str, code: str) -> str:
    return f"\x1b[{code}m{text}\x1b[0m"


@dataclass(frozen=True, slots=True)
class Terminal:
    interactive: bool
    color: bool
    columns: int

    @classmethod
    def detect(
        cls, stream: TextIO | None = None, *, no_color: bool = False, env: Mapping[str, str] | None = None
    ) -> Terminal:
        stream = sys.stdout if stream is None else stream
        env = os.environ if env is None else env
        tty = stream.isatty()
        force = env.get("FORCE_COLOR", "")
        disabled = no_color or bool(env.get("NO_COLOR")) or env.get("TERM") == "dumb" or env.get("CLICOLOR") == "0"
        win_vt = (
            sys.platform != "win32"
            or bool(force and force != "0")
            or any(env.get(k) for k in ("WT_SESSION", "TERM_PROGRAM", "ANSICON", "ConEmuANSI"))
            or any(tok in env.get("TERM", "").lower() for tok in ("xterm", "ansi", "vt100", "screen", "tmux", "color"))
        )
        color = tty and win_vt and not disabled and force != "0"
        return cls(tty, color, shutil.get_terminal_size((100, 24)).columns)

    def link(self, url: str, label: str | None = None) -> str:
        url = strip_controls(url)
        if not (self.interactive and self.color and _URL.fullmatch(url)):
            return url
        try:
            if not urlsplit(url).hostname:
                return url
        except ValueError:
            return url
        label = one_line(label) if label else url
        return f"\x1b]8;;{url}\x1b\\{label}\x1b]8;;\x1b\\"

    def present(self, text: str) -> str:
        text = strip_controls(text)
        if not self.interactive:
            return text
        lines = []
        for original in text.split("\n"):
            in_data = False
            for line in wrap_line(original, self.columns):
                if self.color:
                    line, in_data = self._decorate(
                        line,
                        heading=bool(line and not in_data and (not lines or not lines[-1])),
                        in_data=in_data,
                    )
                lines.append(line)
        return "\n".join(lines)

    def _decorate(self, line: str, *, heading: bool, in_data: bool = False) -> tuple[str, bool]:
        def link(match: re.Match[str]) -> str:
            matched = match[0]
            url = matched.rstrip(".,;)]")
            max_label = max(4, self.columns - 5)
            label = url if _cells(url) <= max_label + 1 else f"{url[:max_label]}…"
            return _style(self.link(url, label), "36") + matched[len(url):]

        if (
            heading
            and not in_data
            and "⟦" not in line
            and "⟧" not in line
            and not _URL.search(line)
            and not _MARKS.search(line)
        ):
            return _style(line, "1"), False

        # Never colorize badges or create clickable OSC-8 links inside untrusted ⟦data: ...⟧ spans,
        # including spans that wrap across multiple terminal lines.
        styled: list[str] = []
        pos = 0
        at_start = True
        while pos < len(line):
            if in_data:
                end = line.find("⟧", pos)
                if end == -1:
                    styled.append(line[pos:])
                    pos = len(line)
                else:
                    styled.append(line[pos : end + 1])
                    pos = end + 1
                    in_data = False
                at_start = False
                continue
            start = line.find("⟦data:", pos)
            chunk = line[pos:] if start == -1 else line[pos:start]
            if chunk:
                if at_start:
                    chunk = _LABEL.sub(
                        lambda m: m[1] + _style(m[2], "2" if m[2] in ("Read:", "Freshness:") else "36"),
                        chunk,
                    )
                chunk = _MARKS.sub(lambda m: _style(m[0], _BADGES[m[0]]), chunk)
                chunk = _URL.sub(link, chunk)
                styled.append(chunk)
            if start == -1:
                break
            in_data = True
            pos = start
            at_start = False
        return "".join(styled), in_data

    def progress(self, message: str, stream: TextIO) -> None:
        prefix = _style("Working", "2") if self.color else "Working"
        print(f"{prefix}  {one_line(message)}", file=stream, flush=True)  # noqa: T201

    def error(self, cause: str, next_step: str) -> str:
        head = _style("Error", "1;31") if self.color else "Error"
        return f"{head}  {one_line(cause)}\nNext: {one_line(next_step)}"
