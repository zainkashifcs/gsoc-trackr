"""Split project documents into quotable passages without changing a character that matters."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from html.parser import HTMLParser

_BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
_HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
_UNDERLINE = re.compile(r"^([=\-~^\"'*+`#.:])\1{2,}\s*$")
_DIRECTIVE = re.compile(r"^\s*\.\. (?:_[^:]+:|[\w-]+::.*)\s*$")
_UNSEEN = re.compile(
    r"<!--.*?(?:-->|\Z)|<(\w+)\b[^>]*\bstyle\s*=\s*[\"'][^\"']*display\s*:\s*none[^>]*>.*?(?:</\1>|\Z)",
    re.S | re.I,
)
_SENTENCE_END = re.compile(r"(?<=[.!?])[\"')\]]*\s+(?=[\"'(\[]?[A-Z0-9`*_])")
_ABBREVIATION = re.compile(r"\b(?:e\.g|i\.e|etc|vs|cf|approx|Dr|Mr|Ms|No|Fig)\.$")


@dataclass(frozen=True, slots=True)
class Passage:
    text: str
    line: int
    heading: str
    hidden: bool = False  # inside an HTML comment or an element people cannot see
    item: bool = False  # an entry of a list


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def split_sentences(text: str) -> list[str]:
    parts: list[str] = []
    for piece in _SENTENCE_END.split(squash(text)):
        if parts and _ABBREVIATION.search(parts[-1]):
            parts[-1] = f"{parts[-1]} {piece}"
        else:
            parts.append(piece)
    return [p for p in parts if p]


def markdown_passages(document: str) -> list[Passage]:
    """Sentences of a Markdown or plain text file, with line numbers and the heading above them."""
    passages: list[Passage] = []
    for unseen in _UNSEEN.finditer(document):
        line = document.count("\n", 0, unseen.start()) + 1
        inner = unseen[0].removeprefix("<!--").removesuffix("-->")
        inner = re.sub(r"</?\w[^>]*>", " ", inner) if unseen[1] else inner
        passages += [Passage(s, line, "", hidden=True) for s in split_sentences(inner)]
    visible = _UNSEEN.sub(lambda m: "\n" * m[0].count("\n"), document)
    heading, block, block_line, item = "", [], 1, False

    def flush() -> None:
        nonlocal block
        if block:
            text = " ".join(block)
            passages.extend(Passage(s, block_line, heading, item=item) for s in split_sentences(text))
        block = []

    fenced = False
    for number, line in enumerate(visible.splitlines(), 1):
        if line.lstrip().startswith(("```", "~~~")):
            flush()
            fenced = not fenced
            continue
        found = _HEADING.match(line)
        if found and not fenced:
            flush()
            heading = squash(found.group(2))
            passages.append(Passage(heading, number, heading))
        elif not fenced and not item and len(block) == 1 and _UNDERLINE.match(line):
            heading, block = squash(block[0]), []
            passages.append(Passage(heading, block_line, heading))
        elif not line.strip() or (not fenced and (_UNDERLINE.match(line) or _DIRECTIVE.match(line))):
            flush()
        elif _BULLET.match(line) and not fenced:
            flush()
            block, block_line, item = [_BULLET.sub("", line)], number, True
        else:
            if not block:
                block_line, item = number, False
            block = [*block, line.strip()]
    flush()
    return sorted(passages, key=lambda p: p.line)


class _VisibleText(HTMLParser):
    BLOCKS = {"p", "div", "li", "br", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6", "section",
              "article", "ul", "ol", "table", "blockquote", "pre", "dd", "dt"}  # fmt: skip
    SKIP = {"script", "style", "noscript", "template", "svg"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[tuple[str, bool, bool]] = []
        self._text: list[str] = []
        self._stack: list[tuple[str, bool]] = []

    @property
    def _hidden(self) -> bool:
        return any(hidden for _, hidden in self._stack)

    def _break(self, prefix: str = "") -> None:
        text = squash("".join(self._text))
        if text:
            self.lines.append((text, self._hidden, any(tag == "li" for tag, _ in self._stack)))
        self._text = [prefix]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {k: (v or "").replace(" ", "").lower() for k, v in attrs}
        if tag in self.BLOCKS:
            self._break("#" * int(tag[1]) + " " if re.fullmatch(r"h[1-6]", tag) else "")
        if tag in {"br", "img", "hr", "input", "meta", "link"}:
            return
        style = values.get("style", "")
        unseen = (
            "hidden" in values
            or "display:none" in style
            or "visibility:hidden" in style
            or "font-size:0" in style
            or "opacity:0;" in f"{style};"
        )
        self._stack.append((tag, unseen or tag in self.SKIP))

    def handle_endtag(self, tag: str) -> None:
        if tag in self.BLOCKS:
            self._break()
        for index in range(len(self._stack) - 1, -1, -1):
            if self._stack[index][0] == tag:
                del self._stack[index:]
                break

    def handle_data(self, data: str) -> None:
        if not any(tag in self.SKIP for tag, _ in self._stack):
            self._text.append(data)

    def handle_comment(self, data: str) -> None:
        if squash(data):
            self.lines.append((squash(html.unescape(data)), True, False))

    def close(self) -> None:
        super().close()
        self._break()


def html_passages(document: str) -> list[Passage]:
    parser = _VisibleText()
    parser.feed(document)
    parser.close()
    passages: list[Passage] = []
    heading = ""
    for number, (text, hidden, item) in enumerate(parser.lines, 1):
        found = _HEADING.match(text)
        if found and not hidden:
            heading = squash(found.group(2))
            passages.append(Passage(heading, number, heading))
        elif not found or hidden:
            passages += [Passage(s, number, heading, hidden, item) for s in split_sentences(text)]
    return passages


def passages_of(document: str, content_type: str = "", path: str = "") -> list[Passage]:
    looks_html = "html" in content_type or path.endswith((".html", ".htm"))
    return html_passages(document) if looks_html else markdown_passages(document)
