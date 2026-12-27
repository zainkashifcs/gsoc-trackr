"""Read a checkout and describe its structure. It never runs, imports or installs anything from it."""

from __future__ import annotations

import re
import sys
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath

from gsoc_trackr.engineering.languages import LANGUAGES

MAX_FILE_BYTES = 1_000_000
_VENDORED = re.compile(
    r"(?:^|/)(?:\.git|node_modules|vendor|vendored|third[-_]?party|thirdparty|3rdparty|external|extern|deps|dist|build"
    r"|generated|\.venv|site-packages|gtest|gmock|googletest|googlemock|catch2|doctest)(?:/|$)|(?:^|/)docopt\.py$",
    re.I,
)
# Headers that every C or C++ system has. They say nothing about what a newcomer must install.
_SYSTEM_HEADERS = frozenset(
    [
        "assert",
        "ctype",
        "errno",
        "fcntl",
        "fenv",
        "float",
        "inttypes",
        "io",
        "limits",
        "locale",
        "math",
        "malloc",
        "memory",
        "netdb",
        "poll",
        "process",
        "pthread",
        "signal",
        "stdarg",
        "stdbool",
        "stddef",
        "stdint",
        "stdio",
        "stdlib",
        "string",
        "strings",
        "time",
        "unistd",
        "wchar",
        "wctype",
        "windows",
        "dirent",
        "dlfcn",
        "sched",
        "semaphore",
        "termios",
        "getopt",
        "stdatomic",
        "threads",
        "complex",
        "setjmp",
        "uchar",
        "winsock2",
        "direct",
        "alloca",
        "features",
        "endian",
        "syslog",
    ]
)
_TEST = re.compile(
    r"(?:^|/)(?:tests?|testing|spec|__tests__|unittests?|testsuite)(?:/|$)|(?:^|/)(?:test_[^/]+|[^/]+[_.-](?:test|tests|spec))\.\w+$"
    r"|Tests?\.(?:java|kt|cs|scala)$",
    re.I,
)
_NOTES = re.compile(r"\b(TODO|FIXME|XXX|HACK)\b[:( ]?(.{0,140})")
_SKIPPED = re.compile(
    r"@(?:pytest\.mark\.(?:skip|xfail)|unittest\.skip|Disabled|Ignore|Ignored)\w*[^\n]{0,120}|\bDISABLED_\w+"
    r"|\bt\.Skip\([^\n]{0,120}|#\[ignore[^\n]{0,80}|\b(?:it|describe|test)\.skip\([^\n]{0,100}|\bGTEST_SKIP\(\)[^\n]{0,100}"
)


@dataclass(frozen=True, slots=True)
class SourceFile:
    path: str
    language: str
    lines: int
    test: bool
    imports: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Note:
    path: str
    line: int
    text: str


@dataclass(frozen=True, slots=True)
class Component:
    path: str
    files: int
    lines: int
    test_lines: int
    language: str
    uses: tuple[tuple[str, int], ...]
    used_by: int
    commits: int
    authors: int
    top_author_share: float | None


@dataclass(frozen=True, slots=True)
class Structure:
    languages: Mapping[str, int]
    components: tuple[Component, ...]
    external: tuple[tuple[str, int], ...]  # libraries named by imports, with the number of files using them
    test_lines: int
    code_lines: int
    todo: tuple[Note, ...]
    skipped_tests: tuple[Note, ...]
    commits: int
    authors: int
    files_left_out: int


def walk(root: Path) -> Iterator[tuple[str, Path]]:
    """Files inside the checkout. Links are not followed, so nothing outside it can be read."""
    pending = [root]
    while pending:
        folder = pending.pop()
        for entry in sorted(folder.iterdir()):
            relative = entry.relative_to(root).as_posix()
            if entry.is_symlink() or _VENDORED.search(relative):
                continue
            if entry.is_dir():
                pending.append(entry)
            elif entry.is_file():
                yield relative, entry


def read_text(path: Path) -> str | None:
    if path.stat().st_size > MAX_FILE_BYTES:
        return None
    body = path.read_bytes()
    return None if b"\0" in body[:4096] else body.decode("utf-8", "replace")


def scan(root: Path) -> tuple[list[SourceFile], list[Note], list[Note], int]:
    files, todo, skipped, left_out = [], [], [], 0
    for relative, path in walk(root):
        language = LANGUAGES.get(path.suffix.lower())
        if language is None:
            continue
        text = read_text(path)
        if text is None:
            left_out += 1
            continue
        lines = [
            line
            for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith(language.comment)
        ]
        found = language.imports.findall(text) if language.imports else []
        names = tuple(dict.fromkeys(next(filter(None, f), "") if isinstance(f, tuple) else f for f in found))
        test = bool(_TEST.search(relative))
        files.append(SourceFile(relative, language.name, len(lines), test, tuple(n for n in names if n)))
        for number, line in enumerate(text.splitlines(), 1):
            if len(todo) < 5000 and (note := _NOTES.search(line)):
                todo.append(Note(relative, number, f"{note[1]} {note[2].strip()}"))
            if test and (skip := _SKIPPED.search(line)):
                skipped.append(Note(relative, number, skip[0].strip()))
    return files, todo, skipped, left_out


def _component_of(path: str, crowded: frozenset[str]) -> str:
    """Top folder, or one level deeper where the top folder holds nearly everything."""
    parts = PurePosixPath(path).parts
    depth = 1
    while len(parts) > depth + 1 and "/".join(parts[:depth]) in crowded:
        depth += 1
    return "/".join(parts[:depth]) if len(parts) > 1 else "(root)"


def _crowded(files: Sequence[SourceFile]) -> frozenset[str]:
    """Folders to look inside: they hold over 40% of the code and have folders of their own."""
    total = sum(f.lines for f in files) or 1
    weight: Counter[str] = Counter()
    for file in files:
        parts = PurePosixPath(file.path).parts[:-1]
        for depth in range(1, min(len(parts), 4)):
            weight["/".join(parts[:depth])] += file.lines
    return frozenset(folder for folder, lines in weight.items() if lines > 0.4 * total)


class _Resolver:
    """Decide whether an import names a file of this repository or a library."""

    def __init__(self, files: Iterable[SourceFile]) -> None:
        self.paths = {f.path for f in files}
        self.by_tail: dict[str, set[str]] = {}
        for path in self.paths:
            parts = path.split("/")
            for start in range(len(parts)):
                self.by_tail.setdefault("/".join(parts[start:]), set()).add(path)
        self.modules: dict[str, set[str]] = {}
        for path in self.paths:
            stem = path.rsplit(".", 1)[0]
            parts = stem.removesuffix("/__init__").split("/")
            for start in range(len(parts)):
                self.modules.setdefault(".".join(parts[start:]), set()).add(path)

    def resolve(self, file: SourceFile, name: str) -> tuple[str | None, str | None]:
        """``(path in the repository, library)``. Exactly one of the two, or neither if unclear."""
        if file.language in ("C", "C++", "CUDA", "P4"):
            target = name.strip('<>"')
            near = _normal((PurePosixPath(file.path).parent / target).as_posix())
            if near in self.paths:
                return near, None
            hits = self.by_tail.get(target, set())
            if hits:
                return min(hits, key=lambda p: (len(p), p)), None
            return None, target.split("/")[0] if name.startswith("<") and (
                "/" in target or "." in target
            ) else None
        if name.startswith("."):
            base = PurePosixPath(file.path).parent
            if file.language == "Python":
                up = len(name) - len(name.lstrip("."))
                for _ in range(up - 1):
                    base = base.parent
                stem = (base / name.lstrip(".").replace(".", "/")).as_posix()
            else:
                stem = _normal(f"{base.as_posix()}/{name}")
            hits = [
                p for p in self.paths if p.rsplit(".", 1)[0] in (stem, f"{stem}/index", f"{stem}/__init__")
            ]
            return (min(hits), None) if hits else (None, None)
        dotted = name.replace("::", ".").replace("/", ".").replace("\\", ".")
        while dotted:
            hits = self.modules.get(dotted, set())
            if hits and ("." in dotted or file.language in ("Python", "Fortran", "Rust")):
                return min(hits, key=lambda p: (len(p), p)), None
            dotted = dotted.rpartition(".")[0]
        if file.language == "Go":
            return None, "/".join(name.split("/")[:3]) if "." in name.split("/")[0] else None
        if file.language in ("Java", "Kotlin", "Scala"):
            return None, ".".join(name.split(".")[:3])
        if file.language in ("JavaScript", "TypeScript", "Vue", "Dart"):
            return None, "/".join(name.split("/")[: 2 if name.startswith("@") else 1])
        return None, re.split(r"[.:\\/]", name)[0]


def _normal(path: str) -> str:
    parts: list[str] = []
    for part in path.split("/"):
        if part == "..":
            parts = parts[:-1]
        elif part not in ("", "."):
            parts = [*parts, part]
    return "/".join(parts)


def _headers_follow_sources(files: Sequence[SourceFile]) -> list[SourceFile]:
    """A ``.h`` file is C++ where most source files are."""
    plain = sum(f.path.endswith(".c") for f in files)
    plus = sum(f.language == "C++" for f in files)
    if plus <= plain:
        return list(files)
    return [replace(f, language="C++") if f.path.endswith(".h") else f for f in files]


def _part_of_language(library: str, language: str) -> bool:
    if language == "Python":
        return library in sys.stdlib_module_names
    if language in ("C", "C++"):
        return library.removesuffix(".h") in _SYSTEM_HEADERS or library in (
            "sys",
            "arpa",
            "netinet",
            "net",
            "linux",
            "ext",
        )
    if language in ("JavaScript", "TypeScript"):
        return library.startswith("node:")
    if language in ("Java", "Kotlin", "Scala"):
        return library.split(".")[0] in ("java", "javax", "kotlin", "scala")
    if language == "Rust":
        return library in ("std", "core", "alloc", "crate", "self", "super")
    return False


def describe(root: Path, commits: Sequence[tuple[str, str, list[str]]] = ()) -> Structure:
    files, todo, skipped, left_out = scan(root)
    files = _headers_follow_sources(files)
    crowded = _crowded(files)
    home = {f.path: _component_of(f.path, crowded) for f in files}
    resolver = _Resolver(files)
    edges: Counter[tuple[str, str]] = Counter()
    external: Counter[str] = Counter()
    for file in files:
        for name in file.imports:
            inside, library = resolver.resolve(file, name)
            if inside is not None and home[inside] != home[file.path]:
                edges[(home[file.path], home[inside])] += 1
            elif library and not file.test and not _part_of_language(library, file.language):
                external[library] += 1
    work: dict[str, Counter[str]] = {}
    for author, _, touched in commits:
        for component in {_component_of(p, crowded) for p in touched if Path(p).suffix.lower() in LANGUAGES}:
            work.setdefault(component, Counter())[author] += 1
    components = []
    for name in sorted(set(home.values())):
        own = [f for f in files if home[f.path] == name]
        languages: Counter[str] = Counter()
        for f in own:
            languages[f.language] += f.lines
        people = work.get(name, Counter())
        components.append(
            Component(
                path=name,
                files=len(own),
                lines=sum(f.lines for f in own if not f.test),
                test_lines=sum(f.lines for f in own if f.test),
                language=languages.most_common(1)[0][0],
                uses=tuple(
                    sorted(((b, n) for (a, b), n in edges.items() if a == name), key=lambda x: (-x[1], x[0]))
                ),
                used_by=sum(b == name for _, b in edges),
                commits=sum(people.values()),
                authors=len(people),
                top_author_share=max(people.values()) / sum(people.values()) if people else None,
            )
        )
    totals: Counter[str] = Counter()
    for f in files:
        totals[f.language] += f.lines
    return Structure(
        languages=dict(totals.most_common()),
        components=tuple(sorted(components, key=lambda c: (-(c.lines + c.test_lines), c.path))),
        external=tuple(external.most_common(40)),
        test_lines=sum(f.lines for f in files if f.test),
        code_lines=sum(f.lines for f in files if not f.test),
        todo=tuple(todo),
        skipped_tests=tuple(skipped),
        commits=len(commits),
        authors=len({a for a, _, _ in commits}),
        files_left_out=left_out,
    )
