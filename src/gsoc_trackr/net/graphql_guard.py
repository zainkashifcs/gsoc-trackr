"""Decide whether a GraphQL document can only read.

GraphQL sends reads and writes through the same POST, so the HTTP method cannot protect us. This
scans the document's top level and accepts it only if every definition is a query or a fragment.
Anything it does not recognise is refused.
"""

from __future__ import annotations

import re

_TOKEN = re.compile(
    r'"""(?:\\"""|[\s\S])*?"""'  # block string
    r'|"(?:\\.|[^"\\\n])*"'  # string
    r"|#[^\n\r]*"  # comment
    r"|[_A-Za-z][_0-9A-Za-z]*"  # name
    r"|\.\.\.|[{}()\[\]:=!|&$@,]"
    r"|-?[0-9][0-9.eE+-]*"
    r"|\s+|﻿"
)
_OPEN, _CLOSE = frozenset("{(["), frozenset("})]")


def _tokens(document: str) -> list[str]:
    tokens, position = [], 0
    while position < len(document):
        match = _TOKEN.match(document, position)
        if match is None:
            raise ValueError(f"unrecognised GraphQL at offset {position}")
        text = match.group()
        position = match.end()
        if not text.isspace() and text[0] not in "#,﻿":
            tokens.append(text)
    return tokens


def is_read_only(document: str) -> bool:
    """True only for documents made entirely of queries and fragments."""
    try:
        tokens = _tokens(document)
    except ValueError:
        return False
    depth, at_definition, found = 0, True, False
    for text in tokens:
        if depth == 0 and at_definition:
            if text not in {"query", "fragment", "{"}:
                return False
            at_definition, found = False, True
        if text in _OPEN:
            depth += 1
        elif text in _CLOSE:
            depth -= 1
            if depth < 0:
                return False
            # A definition ends with its selection set, not with its variable list.
            at_definition = depth == 0 and text == "}"
    return found and depth == 0 and at_definition
