"""File types, and how each language names the code it depends on."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Language:
    name: str
    imports: re.Pattern[str] | None
    comment: str


_C = re.compile(r'^\s*#\s*include\s*([<"][^>"]+[>"])', re.M)
_PY = re.compile(r"^\s*(?:from\s+(\.*[\w.]*)\s+import|import\s+([\w.]+))", re.M)
_JS = re.compile(r"""(?:from|import|require\()\s*['"]([^'"]+)['"]""")
_JAVA = re.compile(r"^\s*import\s+(?:static\s+)?([\w.]+)", re.M)
_GO = re.compile(r'^\s*(?:import\s+)?(?:[\w.]+\s+)?"([\w./-]+)"\s*$', re.M)
_RUST = re.compile(r"^\s*(?:pub\s+)?(?:use|mod|extern crate)\s+([\w:]+)", re.M)
_RUBY = re.compile(r"""^\s*require(?:_relative)?\s+['"]([^'"]+)['"]""", re.M)
_R = re.compile(r"\b(?:library|require)\(\s*['\"]?([\w.]+)")
_PHP = re.compile(r"^\s*use\s+([\w\\]+)", re.M)

LANGUAGES: dict[str, Language] = {
    **dict.fromkeys((".c", ".h"), Language("C", _C, "//")),
    **dict.fromkeys(
        (".cc", ".cpp", ".cxx", ".hpp", ".hh", ".hxx", ".ipp", ".inl"), Language("C++", _C, "//")
    ),
    ".cu": Language("CUDA", _C, "//"),
    **dict.fromkeys((".py", ".pyi", ".pyx"), Language("Python", _PY, "#")),
    **dict.fromkeys((".js", ".jsx", ".mjs", ".cjs"), Language("JavaScript", _JS, "//")),
    **dict.fromkeys((".ts", ".tsx"), Language("TypeScript", _JS, "//")),
    ".java": Language("Java", _JAVA, "//"),
    **dict.fromkeys((".kt", ".kts"), Language("Kotlin", _JAVA, "//")),
    ".scala": Language("Scala", _JAVA, "//"),
    ".go": Language("Go", _GO, "//"),
    ".rs": Language("Rust", _RUST, "//"),
    ".rb": Language("Ruby", _RUBY, "#"),
    ".r": Language("R", _R, "#"),
    ".jl": Language("Julia", re.compile(r"^\s*(?:using|import)\s+([\w.]+)", re.M), "#"),
    ".php": Language("PHP", _PHP, "//"),
    ".swift": Language("Swift", re.compile(r"^\s*import\s+(\w+)", re.M), "//"),
    ".dart": Language("Dart", _JS, "//"),
    **dict.fromkeys(
        (".f90", ".f", ".f95"), Language("Fortran", re.compile(r"^\s*use\s+(\w+)", re.M | re.I), "!")
    ),
    ".hs": Language("Haskell", re.compile(r"^\s*import\s+(?:qualified\s+)?([\w.]+)", re.M), "--"),
    ".ex": Language("Elixir", None, "#"),
    ".lua": Language("Lua", None, "--"),
    ".pl": Language("Perl", None, "#"),
    ".sh": Language("Shell", None, "#"),
    ".p4": Language("P4", _C, "//"),
    ".vue": Language("Vue", _JS, "//"),
    ".cs": Language("C#", re.compile(r"^\s*using\s+([\w.]+)\s*;", re.M), "//"),
}
