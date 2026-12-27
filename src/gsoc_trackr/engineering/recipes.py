"""Shell recipes for the common build systems. They only ever run inside the sandbox.

Each recipe has three steps. ``fetch`` has a network and gets the source, the toolchain and the dependencies.
``build`` and ``test`` have none. A project that does not fit gets its own recipe from the caller.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass, replace


@dataclass(frozen=True, slots=True)
class Recipe:
    name: str
    fetch: str
    build: str
    test: str
    size_mb: int = 3000
    enter: str = ""  # makes the toolchain available to a script that runs in the source folder


@dataclass(frozen=True, slots=True)
class TestCount:
    passed: int
    failed: int
    skipped: int


_CLONE = "git clone --quiet --depth 1 --recurse-submodules --shallow-submodules '{url}' src && cd src && git rev-parse HEAD"
_UV = (
    "mkdir -p /work/tools/bin && curl -fsSL https://github.com/astral-sh/uv/releases/latest/download/"
    "uv-x86_64-unknown-linux-gnu.tar.gz | tar xz -C /work/tools/bin --strip-components=1"
)
_CMAKE_FLAGS = "-DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=ON"
_JOBS = "$(( $(nproc) > 6 ? 6 : $(nproc) ))"

_RECIPES = (
    ("Cargo.toml", Recipe(
        "Cargo",
        "curl -fsSL https://sh.rustup.rs | sh -s -- -y -q --profile minimal && . $HOME/.cargo/env\n{clone}\ncargo fetch",
        ". $HOME/.cargo/env && cd src && cargo build --offline --all-targets",
        ". $HOME/.cargo/env && cd src && cargo test --offline --no-fail-fast",
        enter=". $HOME/.cargo/env && export CARGO_NET_OFFLINE=true",
    )),
    ("go.mod", Recipe(
        "Go modules",
        "v=$(curl -fsSL 'https://go.dev/VERSION?m=text' | sed -n 1p)\nmkdir -p /work/tools"
        "\ncurl -fsSL https://go.dev/dl/$v.linux-amd64.tar.gz | tar xz -C /work/tools"
        "\nexport PATH=/work/tools/go/bin:$PATH\n{clone}\ngo mod download all",
        "export PATH=/work/tools/go/bin:$PATH GOFLAGS=-mod=mod GOPROXY=off && cd src && go build ./...",
        "export PATH=/work/tools/go/bin:$PATH GOFLAGS=-mod=mod GOPROXY=off && cd src && go test ./...",
        enter="export PATH=/work/tools/go/bin:$PATH GOFLAGS=-mod=mod GOPROXY=off",
    )),
    ("CMakeLists.txt", Recipe(
        "CMake",
        # Many projects download parts while configuring, so configuring belongs to the fetch step.
        "{clone}\ncmake -S . -B build -G Ninja " + _CMAKE_FLAGS,
        f"cd src && cmake --build build -j {_JOBS}",
        f"cd src && ctest --test-dir build --output-on-failure -j {_JOBS} --timeout 300",
    )),
    ("pom.xml", Recipe(
        "Maven",
        "mkdir -p /work/tools/jdk /work/tools/maven"
        "\ncurl -fsSL 'https://api.adoptium.net/v3/binary/latest/21/ga/linux/x64/jdk/hotspot/normal/eclipse'"
        " | tar xz -C /work/tools/jdk --strip-components=1"
        "\nm=$(curl -fsSL https://repo.maven.apache.org/maven2/org/apache/maven/apache-maven/maven-metadata.xml"
        " | grep -o '<version>3\\.[0-9.]*</version>' | tail -1 | tr -dc '0-9.')"
        "\ncurl -fsSL https://repo.maven.apache.org/maven2/org/apache/maven/apache-maven/$m/apache-maven-$m-bin.tar.gz"
        " | tar xz -C /work/tools/maven --strip-components=1"
        "\nexport JAVA_TOOL_OPTIONS=-Duser.home=/work/home JAVA_HOME=/work/tools/jdk PATH=/work/tools/jdk/bin:/work/tools/maven/bin:$PATH\n{clone}"
        "\nmvn -B -q test -Dmaven.test.failure.ignore=true -Dsurefire.timeout=300",
        "export JAVA_TOOL_OPTIONS=-Duser.home=/work/home JAVA_HOME=/work/tools/jdk PATH=/work/tools/jdk/bin:/work/tools/maven/bin:$PATH && cd src"
        " && mvn -B -o test-compile",
        "export JAVA_TOOL_OPTIONS=-Duser.home=/work/home JAVA_HOME=/work/tools/jdk PATH=/work/tools/jdk/bin:/work/tools/maven/bin:$PATH && cd src"
        " && mvn -B -o test",
        enter="export JAVA_TOOL_OPTIONS=-Duser.home=/work/home JAVA_HOME=/work/tools/jdk PATH=/work/tools/jdk/bin:/work/tools/maven/bin:$PATH",
    )),
    ("pyproject.toml", Recipe(
        "Python package",
        _UV + "\n{clone}\nuv venv --quiet --seed .venv && . .venv/bin/activate"
        "\ngroups=''; for x in test tests testing dev; do grep -Eq \"^$x *=\" pyproject.toml && groups=\"$groups,$x\"; done"
        "\nuv pip install --quiet -e \".[${{groups#,}}]\" || uv pip install --quiet -e ."
        "\nuv pip install --quiet pytest setuptools wheel\nfor x in test tests dev; do uv pip install --quiet --group $x 2>/dev/null || true; done",
        "cd src && . .venv/bin/activate && python -m compileall -q -x '(\\.venv|build)/' . ",
        "cd src && . .venv/bin/activate && python -m pytest -q -x --maxfail=50 -p no:cacheprovider",
        enter=". .venv/bin/activate",
    )),
    ("package.json", Recipe(
        "Node package",
        "v=$(curl -fsSL https://nodejs.org/dist/index.json | grep -o '\"version\":\"v[0-9.]*\"[^}}]*\"lts\":\"' | sed -n 1p"
        " | grep -o 'v[0-9][0-9.]*' | sed -n 1p)\nmkdir -p /work/tools"
        "\ncurl -fsSL https://nodejs.org/dist/$v/node-$v-linux-x64.tar.xz | tar xJ -C /work/tools --strip-components=1"
        "\n{clone}\nif [ -f package-lock.json ]; then npm ci --no-audit --no-fund; else npm install --no-audit --no-fund; fi",
        "cd src && npm run --if-present build",
        "cd src && npm test",
        enter="export PATH=/work/tools/bin:$PATH",
    )),
)  # fmt: skip


def recipe_for(files: Collection[str], url: str) -> Recipe | None:
    """The first known build file at the top of the repository decides."""
    if not re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+?(?:\.git)?", url):
        raise ValueError(f"not a repository address: {url!r}")
    for file, recipe in _RECIPES:
        if file in files:
            return replace(recipe, fetch=recipe.fetch.format(clone=_CLONE.format(url=url)))
    return None


def custom(
    url: str, *, fetch: str = "", build: str = "true", test: str = "true", size_mb: int = 3000
) -> Recipe:
    if not re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+?(?:\.git)?", url):
        raise ValueError(f"not a repository address: {url!r}")
    return Recipe(
        "custom", f"{_CLONE.format(url=url)}\n{fetch}", f"cd src && {build}", f"cd src && {test}", size_mb
    )


def count_tests(output: str) -> TestCount | None:
    """Totals from the reports of common test runners. None if there is no report to read."""
    if m := re.findall(r"^=*\s*((?:\d+ [a-z]+(?:, )?)+) in [\d.]+s", output, re.M):
        found = {k: int(n) for n, k in re.findall(r"(\d+) ([a-z]+)", m[-1])}
        errors = found.get("errors", 0) + found.get("error", 0)
        return TestCount(found.get("passed", 0), found.get("failed", 0) + errors, found.get("skipped", 0))
    if m := re.search(r"(\d+)% tests passed, (\d+) tests? failed out of (\d+)", output):
        return TestCount(
            int(m[3]) - int(m[2]), int(m[2]), len(re.findall(r"\(Skipped\)|\(Disabled\)", output))
        )
    if m := re.findall(r"^test result: \w+\. (\d+) passed; (\d+) failed; (\d+) ignored", output, re.M):
        return TestCount(*(sum(int(row[i]) for row in m) for i in range(3)))
    if m := re.findall(r"Tests run: (\d+), Failures: (\d+), Errors: (\d+), Skipped: (\d+)\s*$", output, re.M):
        run, failed, errors, skipped = (int(x) for x in m[-1])
        return TestCount(run - failed - errors - skipped, failed + errors, skipped)
    ok = len(re.findall(r"^ok\s+\S+\s+[\d.(]", output, re.M))
    bad = len(re.findall(r"^FAIL\s+\S+\s+[\d.\[]", output, re.M))
    if ok or bad:
        return TestCount(ok, bad, 0)  # Go reports packages, not single tests
    if m := re.search(r"^\s*(\d+) tests? passed\s*$", output, re.M):
        bad = re.search(r"^\s*(\d+) tests? failed\s*$", output, re.M)
        return TestCount(int(m[1]), int(bad[1]) if bad else 0, 0)
    node = {k: int(n) for k, n in re.findall(r"^\S+ (pass|fail|skipped) (\d+)$", output, re.M)}
    if "pass" in node:
        return TestCount(node["pass"], node.get("fail", 0), node.get("skipped", 0))
    if m := re.search(r"^Tests:\s+(.+)$", output, re.M):
        found = {k: int(n) for n, k in re.findall(r"(\d+) (\w+)", m[1])}
        return TestCount(found.get("passed", 0), found.get("failed", 0), found.get("skipped", 0))
    return None
