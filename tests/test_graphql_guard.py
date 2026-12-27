from __future__ import annotations

import pytest

from gsoc_trackr.net.graphql_guard import is_read_only

READS = [
    "{ viewer { login } }",
    "query { viewer { login } }",
    "query Q($n: Int = 3, $s: String!) { repository(name: $s) { issues(first: $n) { totalCount } } }",
    'fragment F on Repository { name } query { r: repository(name: "a") { ...F } }',
    "# mutation in a comment\nquery { viewer { login } }",
    'query { search(query: "mutation { x }", type: ISSUE, first: 1) { issueCount } }',
    'query { search(query: """mutation { x } \\""" """, type: ISSUE) { issueCount } }',
    "query A { viewer { login } } query B { viewer { id } }",
    "query { mutation: viewer { login } }",
]
WRITES = [
    'mutation { addStar(input: {starrableId: "x"}) { clientMutationId } }',
    "mutation M($i: AddStarInput!) { addStar(input: $i) { clientMutationId } }",
    "query { viewer { login } } mutation { addStar(input: {}) { clientMutationId } }",
    "query { viewer { login } }\n#x\nmutation{addStar(input:{}){clientMutationId}}",
    "﻿mutation { x }",
    ", , mutation { x }",
    "subscription { x }",
    'query { a(x: "\\"") } mutation { x }',
    'query { a(x: """ " """) } mutation { x }',
    "fragment F on R { a } mutation { x }",
    "query Q @d(a: {b: 1}) { a } mutation { x }",
]
MALFORMED = [
    "",
    "   ",
    "query { a",
    "query { a } }",
    "query",
    "{ a } ~",
    'query { a(x: "unterminated) }',
    "extend type A { b: Int }",
]


@pytest.mark.parametrize("document", READS)
def test_reads_are_allowed(document):
    assert is_read_only(document)


@pytest.mark.parametrize("document", WRITES)
def test_writes_are_refused(document):
    assert not is_read_only(document)


@pytest.mark.parametrize("document", MALFORMED)
def test_anything_not_understood_is_refused(document):
    assert not is_read_only(document)
