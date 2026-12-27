"""What a newcomer needs installed and needs to know, read from build files and CI configuration."""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gsoc_trackr.engineering.analysis import read_text, walk

_RUN = re.compile(r"^(?P<pad>\s*)(?:-\s+)?run:\s*(?P<rest>.*)$")
_INTERESTING = re.compile(
    r"\b(?:cmake|ctest|ninja|make|meson|configure|autogen|bazel|cargo|go (?:build|test|vet)|mvnw?|gradlew?|npm|pnpm|yarn"
    r"|pip|uv|poetry|tox|nox|pytest|python -m|apt(?:-get)? install|brew install|conda|vcpkg|conan|composer|bundle|rake"
    r"|dotnet|sbt|stack|cabal|mix|julia|Rscript)\b"
)
_TESTING = re.compile(
    r"\b(?:ctest|pytest|tox|nox|unittest|cargo test|go test|(?:make|ninja|bazel|meson|npm|yarn|pnpm|mvn\S*|gradlew?|rake|sbt|dotnet|mix)"
    r"(?: \S+)*? (?:run )?(?:test\w*|check)\b|verify)"
)
_BUILDING = re.compile(
    r"\b(?:cmake|ninja|meson (?:setup|compile)|bazel build|cargo build|go build|gradlew? \S*(?:build|assemble)|mvn\S* \S*(?:package|compile|install)"
    r"|pip install|uv sync|poetry install|npm (?:ci|install)|yarn install|\./configure)\b|^make\b"
)
_APT = re.compile(r"\bapt(?:-get)?\s+(?:-\S+\s+)*install\s+(.+)")
# "pip install tox" prepares the machine. "pip install ." and "npm install" belong to the project itself.
_PIP = re.compile(r"\bpip3? install\b[^&|;]*")
_ITSELF = re.compile(r"\s(?:-r|--requirement)\b|[\s\"']\.(?:[\s/\[\"']|$)")
_TOOLS = re.compile(
    r"\b(?:(?:npm|pnpm|yarn) (?:install|add)(?: -\S+)* [^-\s&|;]"
    r"|(?:brew|choco|conda|mamba|dnf|yum|apk|vcpkg|scoop|winget)\b[^&|;]*? (?:install|add) )[^&|;]*"
)
# The workflow that tests on Linux shows a newcomer the way. Those for releases or other systems come last.
_ASIDE = re.compile(
    r"windows|mac|osx|cygwin|wasm|doc|lint|format|style|release|publish|deploy|wheel|night|codeql|stale|bench|cover|remote"
)
_RUNS_ON = re.compile(r"^\s*(?:-\s+)?runs-on:\s*(?P<on>.*)$")
_LINUX = re.compile(r"\b(?:ubuntu|linux|debian|fedora|centos|alpine)\b", re.I)
_NOT_LINUX = re.compile(r"\b(?:windows|macos)\b", re.I)
# "Fetch, unpack, change into it, build" is how a step installs something that the project needs.
_FETCHES = re.compile(r"\b(?:git clone|curl|wget|tar|unzip)\b")
_ENTERS = re.compile(r"(?:^|[;&|]\s*)(?:cd|pushd)\s+(?!\.\.|-)\S", re.M)
_NO_COMMAND = re.compile(r"^(?:#|name:|@?rem\b)", re.I)
_ONLY_LOOKS = re.compile(r"^(?:cd|pushd) \S+$|^\S+ --version$")
_GENERAL = re.compile(r"build|linux|ubuntu|main|(?<![a-z])ci(?![a-z])")
_GUIDE = re.compile(
    r"(?:^|/)(?:contributing|building|install|hacking|developing|development)[^/.]*(?:\.(?:md|rst|txt|adoc|org|html?))?$",
    re.I,
)
_TRANSLATION = re.compile(r"/(?!en/)[a-z]{2}(?:[-_][A-Za-z]{2,4})?/")


@dataclass(frozen=True, slots=True)
class Fact:
    """One prerequisite and the file that says so."""

    kind: str  # toolchain, library, system, package_manager
    name: str
    detail: str
    file: str


@dataclass(frozen=True, slots=True)
class CiCommand:
    command: str
    file: str
    line: int
    purpose: str  # build, test, setup
    elsewhere: bool = False  # in a job for Windows or macOS


def ci_commands(text: str, file: str) -> list[CiCommand]:
    """Shell lines from ``run:`` steps. A small reader for one shape, not a YAML parser."""
    found: list[CiCommand] = []
    lines = text.splitlines()
    index, elsewhere = 0, False
    while index < len(lines):
        if job := _RUNS_ON.match(lines[index]):
            # The system may stand in a list for several jobs, in another line of the file.
            elsewhere = _elsewhere(text if "$" in job["on"] or not job["on"] else job["on"])
        step = _RUN.match(lines[index])
        if not step:
            index += 1
            continue
        rest, start = step["rest"].strip(), index + 1
        index += 1
        if rest and rest[0] not in "|>":
            found += _command(rest.strip("'\""), file, start, elsewhere)
            continue
        pad = len(step["pad"])
        pending, before = "", ""
        while index < len(lines) and (not lines[index].strip() or _indent(lines[index]) > pad):
            text_line = lines[index].strip()
            index += 1
            if text_line.endswith("\\"):
                pending += text_line[:-1] + " "
                continue
            found += _command(pending + text_line, file, index, elsewhere, before)
            before += f"{pending}{text_line}\n"
            pending = ""
    return found


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _elsewhere(systems: str) -> bool:
    return bool(_NOT_LINUX.search(systems)) and not _LINUX.search(systems)


def _command(line: str, file: str, number: int, elsewhere: bool, before: str = "") -> list[CiCommand]:
    """``before`` holds the earlier lines of the same step."""
    line = re.sub(r"\s+", " ", line).strip().removeprefix("command: ")
    if _NO_COMMAND.search(line) or not _INTERESTING.search(line):
        return []
    purpose = "setup" if _in_foreign_code(f"{before}{line}") else _purpose(line)
    return [CiCommand(line[:300], file, number, purpose, elsewhere)]


def _in_foreign_code(script: str) -> bool:
    fetched = _FETCHES.search(script)
    return bool(fetched and _ENTERS.search(script, fetched.end()))


def _purpose(line: str) -> str:
    if _APT.search(line) or _ONLY_LOOKS.search(line):
        return "setup"
    line = _PIP.sub(lambda found: found[0] if _ITSELF.search(found[0]) else " ", line)
    line = _TOOLS.sub(" ", line)
    return "test" if _TESTING.search(line) else "build" if _BUILDING.search(line) else "setup"


def _telling(workflow: Path) -> tuple[bool, int, int, str]:
    name = workflow.stem.lower()
    kind = 0 if "test" in name else 1 if _GENERAL.search(name) else 2
    return bool(_ASIDE.search(name)), kind, len(name), name


def _pyproject(text: str, file: str) -> list[Fact]:
    data = tomllib.loads(text)
    project = data.get("project", {})
    facts = []
    if version := project.get("requires-python"):
        facts.append(Fact("toolchain", "Python", version, file))
    if backend := data.get("build-system", {}).get("build-backend"):
        facts.append(Fact("package_manager", "Python build backend", backend, file))
    facts += [Fact("library", _requirement(d), d, file) for d in project.get("dependencies", ())]
    return facts


def _requirement(text: str) -> str:
    return re.split(r"[\s<>=!~;\[(@]", text.strip(), maxsplit=1)[0]


def _requirements_txt(text: str, file: str) -> list[Fact]:
    rows = (line.split("#")[0].strip() for line in text.splitlines())
    return [
        Fact("library", _requirement(r), r, file)
        for r in rows
        if r and not r.startswith(("-", "git+", "http"))
    ]


def _package_json(text: str, file: str) -> list[Fact]:
    data = json.loads(text)
    facts = [Fact("toolchain", name, str(v), file) for name, v in (data.get("engines") or {}).items()]
    facts += [Fact("library", name, str(v), file) for name, v in (data.get("dependencies") or {}).items()]
    return facts


def _cargo(text: str, file: str) -> list[Fact]:
    data = tomllib.loads(text)
    package = data.get("package", {})
    workspace = data.get("workspace", {})
    facts = []
    version = package.get("rust-version") or workspace.get("package", {}).get("rust-version")
    if isinstance(version, str):
        facts.append(Fact("toolchain", "Rust", f">={version}", file))
    for table in (data.get("dependencies", {}), workspace.get("dependencies", {})):
        for name, value in table.items():
            detail = value if isinstance(value, str) else str(value.get("version", "in workspace"))
            facts.append(Fact("library", name, detail, file))
    return facts


def _go_mod(text: str, file: str) -> list[Fact]:
    facts = [Fact("toolchain", "Go", f">={v}", file) for v in re.findall(r"^go ([\d.]+)", text, re.M)]
    for name, version, indirect in re.findall(
        r"^\s*(?:require )?([\w./-]+\.[\w./-]+) (v\S+)(.*)$", text, re.M
    ):
        if "indirect" not in indirect:
            facts.append(Fact("library", name, version, file))
    return facts


def _cmake(text: str, file: str) -> list[Fact]:
    facts = [
        Fact("toolchain", "CMake", f">={v}", file)
        for v in re.findall(r"cmake_minimum_required\s*\(\s*VERSION\s+([\d.]+)", text, re.I)
    ]
    facts += [
        Fact("toolchain", "C++ standard", f"C++{v}", file)
        for v in re.findall(r"CMAKE_CXX_STANDARD\s+(\d\d)|cxx_std_(\d\d)", text)
        for v in [v[0] or v[1]]
    ]
    for name, rest in re.findall(r"find_package\s*\(\s*([\w-]+)([^)]*)\)", text, re.I):
        version = re.match(r"\s+([\d.]+)", rest)
        need = "required" if "REQUIRED" in rest else "optional"
        facts.append(Fact("library", name, f"{version[1]}, {need}" if version else need, file))
    return facts


def _pom(text: str, file: str) -> list[Fact]:
    versions = re.findall(r"<(?:maven\.compiler\.(?:release|source)|java\.version|release)>([\d.]+)</", text)
    facts = [Fact("toolchain", "Java", f">={versions[0]}", file)] if versions else []
    own = re.sub(r"<(dependencyManagement|build|profiles)>.*?</\1>", "", text, flags=re.S)
    for name, scope in re.findall(
        r"<dependency>.*?<artifactId>([^<]+)</artifactId>(.*?)</dependency>", own, re.S
    ):
        if "<scope>test" not in scope:
            facts.append(Fact("library", name, "Maven", file))
    return facts


def _gradle(text: str, file: str) -> list[Fact]:
    versions = re.findall(r"(?:JavaVersion\.VERSION_|JavaLanguageVersion\.of\(|jvmToolchain\()([\d_]+)", text)
    facts = [Fact("toolchain", "Java", versions[0].replace("_", "."), file)] if versions else []
    for name in re.findall(r"^\s*(?:implementation|api)\s*\(?\s*['\"]([\w.-]+:[\w.-]+)", text, re.M):
        facts.append(Fact("library", name, "Gradle", file))
    return facts


def _r_description(text: str, file: str) -> list[Fact]:
    facts = []
    for field in ("Depends", "Imports", "LinkingTo"):
        block = re.search(rf"^{field}:\s*(.*?)(?=^\S|\Z)", text, re.M | re.S)
        for item in block[1].split(",") if block else ():
            name = item.strip()
            if name:
                kind = "toolchain" if name.startswith("R ") or name == "R" else "library"
                facts.append(Fact(kind, name.split("(")[0].strip(), name, file))
    return facts


_READERS: dict[str, Callable[[str, str], list[Fact]]] = {
    "pyproject.toml": _pyproject,
    "requirements.txt": _requirements_txt,
    "package.json": _package_json,
    "Cargo.toml": _cargo,
    "go.mod": _go_mod,
    "CMakeLists.txt": _cmake,
    "pom.xml": _pom,
    "build.gradle": _gradle,
    "build.gradle.kts": _gradle,
    "DESCRIPTION": _r_description,
}
_BUILD_SYSTEMS = (
    ("CMakeLists.txt", "CMake"), ("meson.build", "Meson"), ("BUILD.bazel", "Bazel"), ("configure.ac", "Autotools"),
    ("Cargo.toml", "Cargo"), ("go.mod", "Go modules"), ("pom.xml", "Maven"), ("build.gradle", "Gradle"),
    ("build.gradle.kts", "Gradle"), ("pyproject.toml", "Python package"), ("setup.py", "Python setup.py"),
    ("package.json", "Node package"), ("Makefile", "Make"), ("DESCRIPTION", "R package"), ("Gemfile", "Bundler"),
    ("composer.json", "Composer"), ("SConstruct", "SCons"),
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Prerequisites:
    build_systems: tuple[tuple[str, str], ...]
    facts: tuple[Fact, ...]
    commands: tuple[CiCommand, ...]
    system_packages: tuple[str, ...]
    guides: tuple[str, ...]

    def of(self, kind: str) -> list[Fact]:
        return [f for f in self.facts if f.kind == kind]


def read_prerequisites(root: Path) -> Prerequisites:
    names = [relative for relative, _ in walk(root)]
    present = set(names)
    systems = tuple(dict.fromkeys((label, file) for file, label in _BUILD_SYSTEMS if file in present))
    facts: list[Fact] = []
    for relative in sorted(names, key=lambda n: (n.count("/"), n)):
        reader = _READERS.get(relative.rsplit("/", 1)[-1])
        # The top two levels say what the project needs. Deeper files are usually examples.
        if reader is None or relative.count("/") > 1:
            continue
        text = read_text(root / relative)
        try:
            facts += reader(text, relative) if text else []
        except (ValueError, TypeError, AttributeError):
            continue  # an unreadable manifest is the project's problem, not a reason to stop
    commands: list[CiCommand] = []
    for folder in (".github/workflows", ".circleci"):
        for path in sorted((root / folder).glob("*.y*ml"), key=_telling) if (root / folder).is_dir() else ():
            if text := read_text(path):
                commands += ci_commands(text, path.relative_to(root).as_posix())
    packages = [w for c in commands if (m := _APT.search(c.command)) for w in m[1].split()]
    clean = [p for p in packages if re.fullmatch(r"[a-z0-9][a-z0-9+.-]+", p)]
    guides = [n for n in names if _GUIDE.search(n) and not _TRANSLATION.search(n)]
    return Prerequisites(
        systems,
        _unique(facts),
        _first_of_each(sorted(commands, key=lambda c: c.elsewhere)),
        tuple(dict.fromkeys(clean)),
        tuple(sorted(guides, key=lambda g: (g.count("/"), g))[:8]),
    )


def _first_of_each(commands: list[CiCommand]) -> tuple[CiCommand, ...]:
    first: dict[str, CiCommand] = {}
    for command in commands:
        first.setdefault(command.command, command)
    return tuple(first.values())


def _unique(facts: list[Fact]) -> tuple[Fact, ...]:
    first: dict[tuple[str, str], Fact] = {}
    for fact in facts:
        first.setdefault((fact.kind, fact.name.lower()), fact)
    return tuple(first.values())


def as_values(prerequisites: Prerequisites) -> dict[str, Any]:
    return {
        "build_systems": [list(s) for s in prerequisites.build_systems],
        "toolchain": [[f.name, f.detail, f.file] for f in prerequisites.of("toolchain")],
        "libraries": [[f.name, f.detail, f.file] for f in prerequisites.of("library")][:40],
        "system_packages": list(prerequisites.system_packages[:40]),
        "build": [[c.command, f"{c.file}:{c.line}"] for c in prerequisites.commands if c.purpose == "build"][
            :12
        ],
        "test": [[c.command, f"{c.file}:{c.line}"] for c in prerequisites.commands if c.purpose == "test"][
            :12
        ],
        "guides": list(prerequisites.guides),
    }
