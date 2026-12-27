"""Static analysis of a small invented repository. Nothing in it is ever executed."""

from __future__ import annotations

import subprocess

import pytest

from gsoc_trackr.engineering import checkout as checkout_module
from gsoc_trackr.engineering.analysis import describe
from gsoc_trackr.engineering.checkout import changes, head
from gsoc_trackr.engineering.prerequisites import ci_commands, read_prerequisites
from gsoc_trackr.engineering.recipes import count_tests, custom, recipe_for

FILES = {
    "CMakeLists.txt": "cmake_minimum_required(VERSION 3.20)\nset(CMAKE_CXX_STANDARD 20)\n"
                      "find_package(fmt 10 REQUIRED)\nfind_package(Doxygen)\n",
    "src/core/engine.h": "#pragma once\nstruct Engine {};\n",
    "src/core/engine.cpp": '#include "engine.h"\n#include <vector>\n// TODO: free the pool\nint run() { return 1; }\n',
    "src/net/socket.cpp": '#include "core/engine.h"\n#include <boost/asio.hpp>\nint open() { return 2; }\n',
    "src/tools/main.cpp": '#include "../core/engine.h"\nint main() { return 0; }\n',
    "tests/engine_test.cpp": '#include "core/engine.h"\n#include <gtest/gtest.h>\nTEST(Engine, DISABLED_Slow) {}\n',
    "python/pkg/__init__.py": "from .helper import go\n",
    "python/pkg/helper.py": "import numpy\nimport os\ndef go():\n    pass\n",
    "third_party/zlib/zlib.c": "int z;\n" * 500,
    "CONTRIBUTING.md": "Build it.\n",
    ".github/workflows/ci.yml": "jobs:\n  t:\n    steps:\n      - run: sudo apt-get install -y ninja-build libfmt-dev\n"
                                "      - name: Build\n        run: |\n          cmake -B build \\\n            -G Ninja\n"
                                "          cmake --build build\n      - run: ctest --test-dir build\n      - run: echo hi\n",
}  # fmt: skip


@pytest.fixture
def tree(tmp_path):
    for name, text in FILES.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path


def test_structure(tree):
    commits = [("a@x", "2026-01-01", ["src/core/engine.cpp"]), ("a@x", "2026-01-02", ["src/core/engine.h", "README"]),
               ("b@x", "2026-01-03", ["src/net/socket.cpp"])]  # fmt: skip
    found = describe(tree, commits)
    parts = {c.path: c for c in found.components}
    assert {"src/core", "src/net", "src/tools", "tests"} <= set(parts)
    assert dict(parts["src/net"].uses) == {"src/core": 1}
    assert parts["src/core"].used_by == 3
    assert (parts["src/core"].commits, parts["src/core"].authors, parts["src/core"].top_author_share) == (
        2,
        1,
        1.0,
    )
    assert dict(found.external)["boost"] == 1
    assert "numpy" in dict(found.external)
    assert not any("third_party" in c for c in parts)
    assert [n.text for n in found.todo] == ["TODO free the pool"]
    assert found.skipped_tests[0].path == "tests/engine_test.cpp"


def test_prerequisites_name_their_file(tree):
    needs = read_prerequisites(tree)
    assert needs.build_systems == (("CMake", "CMakeLists.txt"),)
    assert {(f.name, f.detail) for f in needs.of("toolchain")} == {
        ("CMake", ">=3.20"),
        ("C++ standard", "C++20"),
    }
    assert [(f.name, f.detail, f.file) for f in needs.of("library")] == [
        ("fmt", "10, required", "CMakeLists.txt"), ("Doxygen", "optional", "CMakeLists.txt")
    ]  # fmt: skip
    assert needs.system_packages == ("ninja-build", "libfmt-dev")
    assert [(c.command, c.purpose) for c in needs.commands if c.purpose != "setup"] == [
        ("cmake -B build -G Ninja", "build"),
        ("cmake --build build", "build"),
        ("ctest --test-dir build", "test"),
    ]
    assert needs.guides == ("CONTRIBUTING.md",)


def test_ci_reader_keeps_line_numbers():
    [command] = ci_commands("a:\n  - run: pytest -q\n", "ci.yml")
    assert (command.line, command.purpose) == (2, "test")


@pytest.mark.parametrize(
    ("line", "purpose"),
    [
        ("pip install -Uq PyGithub", "setup"),
        ("python -m pip install tox", "setup"),
        ("pip install --user --upgrade pip", "setup"),
        ("npm install -g pnpm", "setup"),
        ("brew install ccache ninja", "setup"),
        ("choco install ninja --yes --no-progress", "setup"),
        ("sudo dnf install -y cmake && cmake -B build", "build"),
        ("conda run -n dev pytest", "test"),
        ("pip install tox && tox -e py", "test"),
        ("python -m pip install --no-build-isolation --editable .[dev]", "build"),
        ('pip install --verbose ".[test]"', "build"),
        ("pip install -r requirements.txt", "build"),
        ("npm install --legacy-peer-deps", "build"),
        ("npm ci", "build"),
    ],
)
def test_installing_tools_by_name_is_neither_a_build_nor_a_test(line, purpose):
    [command] = ci_commands(f"a:\n  - run: {line}\n", "ci.yml")
    assert command.purpose == purpose


def test_commands_come_from_the_workflows_that_test_first(tree):
    for name in ("cygwin", "autoclose_schedule", "codeql", "tests", "windows-tests", "pixi_tests"):
        workflow = tree / ".github" / "workflows" / f"{name}.yml"
        workflow.write_text(f"a:\n  - run: make\n  - run: pytest --{name}\n", encoding="utf-8")
    commands = read_prerequisites(tree).commands
    assert (commands[0].command, commands[0].file, commands[0].line) == (
        "make",
        ".github/workflows/tests.yml",
        2,
    )
    tests = [c.file.rsplit("/", 1)[-1] for c in commands if c.purpose == "test"]
    assert tests == [
        "tests.yml", "pixi_tests.yml", "ci.yml", "autoclose_schedule.yml", "windows-tests.yml", "codeql.yml", "cygwin.yml"
    ]  # fmt: skip


def test_jobs_on_other_systems_come_last_whatever_the_file_is_called(tree):
    folder = tree / ".github" / "workflows"
    (folder / "ci.yml").unlink()
    (folder / "test.yml").write_text(
        "jobs:\n  a:\n    runs-on: windows-latest\n    steps:\n      - run: pytest --on-windows\n"
        "  b:\n    runs-on: ubuntu-24.04\n    steps:\n      - run: pytest --on-linux\n",
        encoding="utf-8",
    )
    (folder / "linux.yml").write_text(
        "jobs:\n  a:\n    runs-on: ubuntu-latest\n    steps:\n      - run: pytest --later\n", encoding="utf-8"
    )
    (folder / "unit-tests.yml").write_text(
        "jobs:\n  a:\n    strategy:\n      matrix:\n        os: [macos-14, windows-2022]\n"
        "    runs-on: ${{ matrix.os }}\n    steps:\n      - run: pytest --on-both\n",
        encoding="utf-8",
    )
    tests = [c.command.split("--")[1] for c in read_prerequisites(tree).commands if c.purpose == "test"]
    assert tests == ["on-linux", "later", "on-windows", "on-both"]


def test_guides_are_documents_in_english(tree):
    names = ("INSTALL", "docs/development_setup.rst", "docs/en/building.md", "docs/es/building.md", "docs/zh-Hans/building.md",
             "stats/developmental_connections.csv", "docs/install.js", "scripts/install_dependencies.sh")  # fmt: skip
    for name in names:
        (tree / name).parent.mkdir(parents=True, exist_ok=True)
        (tree / name).write_text("x\n", encoding="utf-8")
    assert read_prerequisites(tree).guides == (
        "CONTRIBUTING.md", "INSTALL", "docs/development_setup.rst", "docs/en/building.md"
    )  # fmt: skip


def test_links_out_of_the_checkout_are_not_followed(tree, tmp_path_factory):
    outside = tmp_path_factory.mktemp("secret") / "key.py"
    outside.write_text("import stolen\n")
    try:
        (tree / "src" / "link.py").symlink_to(outside)
    except OSError:
        pytest.skip("this account cannot create links")
    assert "stolen" not in dict(describe(tree).external)


def test_clone_runs_no_hooks_and_keeps_no_credentials(tmp_path, monkeypatch):
    origin = tmp_path / "origin"
    origin.mkdir()
    marker = tmp_path / "ran"
    template = tmp_path / "template" / "hooks"
    template.mkdir(parents=True)
    hook = template / "post-checkout"
    hook.write_text(f"#!/bin/sh\ntouch '{marker.as_posix()}'\n")
    hook.chmod(0o755)
    run = ["git", "-c", "user.name=t", "-c", "user.email=t@example.org"]
    subprocess.run([*run, "init", "-q", "-b", "main"], cwd=origin, check=True)
    (origin / "a.py").write_text("x = 1\n")
    subprocess.run([*run, "add", "."], cwd=origin, check=True)
    subprocess.run([*run, "commit", "-qm", "one"], cwd=origin, check=True)
    monkeypatch.setenv("GIT_TEMPLATE_DIR", str(template.parent))
    monkeypatch.setenv("GITHUB_TOKEN", "canary")
    environment = checkout_module._environment()
    assert "GITHUB_TOKEN" not in environment
    assert "GIT_TEMPLATE_DIR" not in environment
    monkeypatch.setattr(
        checkout_module, "_SAFE", (*checkout_module._SAFE, "-c", "protocol.file.allow=always")
    )
    target = tmp_path / "copy"
    checkout_module._git("clone", "--quiet", origin.as_uri(), str(target))
    assert not marker.exists()
    commit, when = head(target)
    assert len(commit) == 40
    assert checkout_module.branch(target) == "main"
    assert changes(target) == [("t@example.org", when, ["a.py"])]


def test_paths_longer_than_windows_usually_allows_are_read_and_removed(tmp_path, monkeypatch):
    name = "/".join(["a" * 60] * 5) + "/deep.py"
    origin, target = tmp_path / "origin", tmp_path / "copy"
    origin.mkdir()

    def git(*arguments, text=None):
        line = ["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *arguments]
        done = subprocess.run(line, cwd=origin, input=text, capture_output=True, check=True)
        return done.stdout.decode().strip()

    git("init", "-q", "-b", "main")
    # The file goes straight into the history, because not every system could create it here.
    blob = git("hash-object", "-w", "--stdin", text=b"import numpy\n")
    git("update-index", "--add", "--cacheinfo", f"100644,{blob},{name}")
    git("commit", "-qm", "one")
    monkeypatch.setattr(
        checkout_module, "_SAFE", (*checkout_module._SAFE, "-c", "protocol.file.allow=always")
    )
    checkout_module._git("clone", "--quiet", origin.as_uri(), str(target))
    found = describe(checkout_module.readable(target), changes(target))
    assert (found.code_lines, dict(found.external)) == (1, {"numpy": 1})
    checkout_module.remove(target)
    assert not target.exists()


@pytest.mark.parametrize(
    ("trouble", "said"),
    [
        (FileNotFoundError("git"), "git is not installed"),
        (subprocess.TimeoutExpired("git", 900), "longer than 15 minutes"),
    ],
)
def test_a_clone_that_fails_says_why_and_leaves_nothing(tmp_path, monkeypatch, trouble, said):
    def run(line, **_):
        partial = tmp_path / "checkouts" / "github.com__a__b.partial"
        partial.mkdir(exist_ok=True)
        (partial / "half.pack").write_text("x")
        raise trouble

    monkeypatch.setattr(checkout_module.subprocess, "run", run)
    with pytest.raises(checkout_module.CheckoutError, match=said):
        checkout_module.checkout("a/b", tmp_path / "checkouts")
    assert list((tmp_path / "checkouts").iterdir()) == []


def test_only_https_can_be_cloned(tmp_path):
    with pytest.raises(checkout_module.CheckoutError):
        checkout_module._git("clone", "ext::sh -c touch% /tmp/x", str(tmp_path / "x"))


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        ("====== 3 failed, 294 passed, 2 skipped in 1.02s ======", (294, 3, 2)),
        ("297 passed in 0.91s", (297, 0, 0)),
        ("90% tests passed, 1 tests failed out of 10\n", (9, 1, 0)),
        (
            "test result: ok. 5 passed; 0 failed; 1 ignored; 0 measured\ntest result: FAILED. 2 passed; 1 failed; 0 ignored;",
            (7, 1, 1),
        ),
        ("ok  \tgithub.com/a/b\t0.012s\nFAIL\tgithub.com/a/c\t0.1s\n", (1, 1, 0)),
        (
            "Tests run: 3, Failures: 0, Errors: 0, Skipped: 0\n[INFO] Tests run: 12, Failures: 1, Errors: 1, Skipped: 2\n",
            (8, 2, 2),
        ),
        ("Tests:       1 failed, 2 skipped, 40 passed, 43 total", (40, 1, 2)),
        ("  32 tests passed\n", (32, 0, 0)),
        ("\u2139 tests 59\n\u2139 pass 57\n\u2139 fail 1\n\u2139 skipped 1\n", (57, 1, 1)),
        ("nothing to see", None),
    ],
)
def test_reports_of_common_test_runners(output, expected):
    found = count_tests(output)
    assert (found and (found.passed, found.failed, found.skipped)) == expected


def test_recipes_accept_only_repository_addresses():
    assert recipe_for({"go.mod", "Makefile"}, "https://github.com/a/b").name == "Go modules"
    assert recipe_for({"Makefile"}, "https://github.com/a/b") is None
    for bad in ("https://github.com/a/b'; rm -rf / #", "https://evil.test/a/b", "https://github.com/a/$(id)"):
        with pytest.raises(ValueError, match="not a repository"):
            recipe_for({"go.mod"}, bad)
        with pytest.raises(ValueError, match="not a repository"):
            custom(bad)


def test_building_what_a_step_fetched_is_no_build_of_the_project():
    text = """
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - name: Install HDF5
        run: |
          curl -O -L https://example.org/hdf5.tar.gz
          tar zxf hdf5.tar.gz
          cd hdf5-1.14
          cmake -B build -DCMAKE_INSTALL_PREFIX=/usr
          make -j 2
      - run: git clone https://example.org/other && cd other && make install
      - run: |
          cd tests
          make all
      - run: |
          wget https://example.org/data.zip
          make data
"""
    commands = {c.command: c.purpose for c in ci_commands(text, "ci.yml")}
    assert commands == {
        "cmake -B build -DCMAKE_INSTALL_PREFIX=/usr": "setup",
        "make -j 2": "setup",
        "git clone https://example.org/other && cd other && make install": "setup",
        "make all": "build",
        "make data": "build",
    }


def test_labels_and_looks_at_versions_are_no_builds():
    text = """
jobs:
  docs:
    steps:
      - run:
          name: make test-doc
          command: make test-doc
      - run: |
          @rem ninja test
          cmake --version
          cd tools/cmake
          make
"""
    assert [(c.command, c.purpose) for c in ci_commands(text, "config.yml")] == [
        ("make test-doc", "test"),
        ("cmake --version", "setup"),
        ("cd tools/cmake", "setup"),
        ("make", "build"),
    ]
