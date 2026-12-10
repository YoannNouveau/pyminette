"""Tests for pyminette's command-line interface."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from pyminette import cli

HAS_GIT = shutil.which("git") is not None


# --------------------------------------------------------------------------
# Fixtures
# --------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def isolated_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """Never touch the real home directory or the real global config."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.delenv("NO_COLOR", raising=False)
    return home


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A fake repo root (just a .git directory) used as the cwd."""
    root = tmp_path / "repo"
    (root / ".git").mkdir(parents=True)
    monkeypatch.chdir(root)
    return root


@pytest.fixture
def git_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A real git repository, for the pre-commit hook tests."""
    if not HAS_GIT:
        pytest.skip("git is not installed")
    root = tmp_path / "gitrepo"
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    monkeypatch.chdir(root)
    return root


def write_global(content: str) -> Path:
    path = cli.user_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


class FakeDiscover:
    """Replaces cli.discover_files and records the ruff command it got."""

    def __init__(self, files: list[Path] | None) -> None:
        self.files = files
        self.cmds: list[list[str]] = []

    def __call__(
        self, cmd: list[str], env: dict[str, str]
    ) -> list[Path] | None:
        self.cmds.append(cmd)
        return self.files


@pytest.fixture
def discovered(monkeypatch: pytest.MonkeyPatch) -> FakeDiscover:
    """Pretend ruff found one Python file, so the checks always run."""
    recorder = FakeDiscover([Path("x.py")])
    monkeypatch.setattr(cli, "discover_files", recorder)
    return recorder


class FakeRunCheck:
    """Replaces cli.run_check and records what would have been run."""

    def __init__(self, failing: tuple[str, ...] = ()) -> None:
        self.calls: list[tuple[str, list[str]]] = []
        self.failing = failing
        self.files: list[Path] | None = None
        self.verbose = False

    def __call__(
        self,
        name: str,
        cmd: list[str],
        env: dict[str, str],
        style: Any,
        files: list[Path] | None = None,
        verbose: bool = False,
    ) -> bool:
        self.calls.append((name, cmd))
        self.files = files
        self.verbose = verbose
        return name not in self.failing

    def cmd(self, name: str) -> list[str]:
        return dict(self.calls)[name]

    @property
    def names(self) -> list[str]:
        return [name for name, _ in self.calls]


@pytest.fixture
def fake(
    monkeypatch: pytest.MonkeyPatch, discovered: FakeDiscover
) -> FakeRunCheck:
    recorder = FakeRunCheck()
    monkeypatch.setattr(cli, "run_check", recorder)
    return recorder


# --------------------------------------------------------------------------
# merge_flake8_lists
# --------------------------------------------------------------------------

class TestMergeFlake8Lists:
    def test_merges_equals_form(self) -> None:
        args = ["--extend-ignore=F401", "--extend-ignore=W291"]
        assert cli.merge_flake8_lists(args) == ["--extend-ignore=F401,W291"]

    def test_merges_separate_value_form(self) -> None:
        args = ["--extend-ignore", "F401", "--extend-ignore=W291"]
        assert cli.merge_flake8_lists(args) == ["--extend-ignore=F401,W291"]

    def test_keeps_select_and_ignore_separate(self) -> None:
        args = ["--extend-select=B", "--extend-ignore=E501"]
        assert sorted(cli.merge_flake8_lists(args)) == [
            "--extend-ignore=E501",
            "--extend-select=B",
        ]

    def test_leaves_other_arguments_alone(self) -> None:
        args = ["--max-complexity=10", "--extend-ignore=F401"]
        assert cli.merge_flake8_lists(args) == [
            "--max-complexity=10",
            "--extend-ignore=F401",
        ]

    def test_no_lists_is_unchanged(self) -> None:
        assert cli.merge_flake8_lists(["--max-complexity=10"]) == [
            "--max-complexity=10"
        ]

    def test_empty(self) -> None:
        assert cli.merge_flake8_lists([]) == []

    def test_dangling_option_does_not_crash(self) -> None:
        assert cli.merge_flake8_lists(["--extend-ignore"]) == [
            "--extend-ignore="
        ]


# --------------------------------------------------------------------------
# load_user_args
# --------------------------------------------------------------------------

class TestLoadUserArgs:
    def load(self, tmp_path: Path, content: str) -> dict[str, list[str]]:
        path = tmp_path / "config.toml"
        path.write_text(content)
        return cli.load_user_args(path)

    def test_valid(self, tmp_path: Path) -> None:
        result = self.load(
            tmp_path,
            '[flake8]\nargs = ["--max-complexity=10"]\n'
            '[ruff]\nargs = ["--extend-select=B"]\n',
        )
        assert result == {
            "flake8": ["--max-complexity=10"],
            "ruff": ["--extend-select=B"],
        }

    def test_empty_file(self, tmp_path: Path) -> None:
        assert self.load(tmp_path, "") == {}

    def test_section_without_args(self, tmp_path: Path) -> None:
        assert self.load(tmp_path, "[mypy]\n") == {"mypy": []}

    def test_unknown_tool(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="unknown section 'black'"):
            self.load(tmp_path, '[black]\nargs = ["--check"]\n')

    def test_unknown_key(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="only accepts"):
            self.load(tmp_path, '[ruff]\nselect = ["B"]\n')

    def test_args_not_a_list(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="only accepts"):
            self.load(tmp_path, '[ruff]\nargs = "--extend-select=B"\n')

    def test_args_not_strings(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="only accepts"):
            self.load(tmp_path, "[ruff]\nargs = [1, 2]\n")

    def test_top_level_key_is_rejected(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError):
            self.load(tmp_path, 'args = ["x"]\n')

    def test_invalid_toml(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError):  # TOMLDecodeError is a ValueError
            self.load(tmp_path, "[flake8\n")


# --------------------------------------------------------------------------
# Config locations
# --------------------------------------------------------------------------

class TestConfigPaths:
    def test_user_config_uses_xdg(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
        assert cli.user_config_path() == (
            tmp_path / "xdg" / "pyminette" / "custom_config.toml"
        )

    def test_user_config_falls_back_to_home(
        self, isolated_env: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("XDG_CONFIG_HOME")
        assert cli.user_config_path() == (
            isolated_env / ".config" / "pyminette" / "custom_config.toml"
        )

    def test_project_root_is_nearest_git_dir(self, repo: Path) -> None:
        sub = repo / "a" / "b"
        sub.mkdir(parents=True)
        os.chdir(sub)
        assert cli.project_root() == repo

    def test_project_root_without_git_is_cwd(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        plain = tmp_path / "plain"
        plain.mkdir()
        monkeypatch.chdir(plain)
        # tmp_path lives outside any repo, so no .git is found above it
        if any((p / ".git").exists() for p in plain.parents):
            pytest.skip("tmp directory is inside a git repository")
        assert cli.project_root() == plain

    def test_git_root_from_subdirectory(self, repo: Path) -> None:
        sub = repo / "a"
        sub.mkdir()
        os.chdir(sub)
        assert cli.git_root() == repo

    def test_git_root_outside_a_repo(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        plain = tmp_path / "plain"
        plain.mkdir()
        monkeypatch.chdir(plain)
        if any((p / ".git").exists() for p in plain.parents):
            pytest.skip("tmp directory is inside a git repository")
        assert cli.git_root() is None

    def test_cache_is_at_repo_root(self, repo: Path) -> None:
        sub = repo / "src"
        sub.mkdir()
        os.chdir(sub)
        assert cli.cache_root() == repo / ".pyminette_cache"

    def test_project_config_default_location_is_repo_root(
        self, repo: Path
    ) -> None:
        sub = repo / "src"
        sub.mkdir()
        os.chdir(sub)
        assert cli.project_config_path() == repo / ".pyminette.toml"

    def test_project_config_found_from_subdirectory(
        self, repo: Path
    ) -> None:
        config = repo / ".pyminette.toml"
        config.write_text("")
        sub = repo / "src" / "deep"
        sub.mkdir(parents=True)
        os.chdir(sub)
        assert cli.project_config_path() == config

    def test_nearest_project_config_wins(self, repo: Path) -> None:
        (repo / ".pyminette.toml").write_text("")
        sub = repo / "sub"
        sub.mkdir()
        nearest = sub / ".pyminette.toml"
        nearest.write_text("")
        os.chdir(sub)
        assert cli.project_config_path() == nearest

    def test_search_stops_at_repo_root(
        self, tmp_path: Path, repo: Path
    ) -> None:
        (tmp_path / ".pyminette.toml").write_text("")  # above the repo
        assert cli.project_config_path() == repo / ".pyminette.toml"


# --------------------------------------------------------------------------
# Bundled config
# --------------------------------------------------------------------------

class TestBundledConfig:
    def test_is_a_single_pyproject_file(self) -> None:
        # ruff only reads [tool.ruff] from a file named pyproject.toml
        assert cli.CONFIG.name == "pyproject.toml"
        assert cli.CONFIG.is_file()

    def test_has_a_table_for_every_tool(self) -> None:
        assert set(cli.TOOLS) <= set(cli.load_bundled_config())

    def test_old_config_files_are_gone(self) -> None:
        names = {path.name for path in cli.CONFIG.parent.iterdir()}
        assert "pyminette.cfg" not in names
        assert "pyminette_ruff.toml" not in names

    def test_bundled_flake8_options(self) -> None:
        args = cli.flake8_args(cli.load_bundled_config()["flake8"])
        assert "--max-line-length=79" in args
        assert "--max-complexity=10" in args
        assert "--exclude=.*/,.*,__pycache__/" in args


class TestFlake8Args:
    def test_scalars(self) -> None:
        assert cli.flake8_args({"max-line-length": 79}) == [
            "--max-line-length=79"
        ]

    def test_lists_are_joined_with_commas(self) -> None:
        assert cli.flake8_args({"extend-ignore": ["E203", "W503"]}) == [
            "--extend-ignore=E203,W503"
        ]

    def test_true_is_a_bare_flag(self) -> None:
        assert cli.flake8_args({"show-source": True}) == ["--show-source"]

    def test_false_is_left_out(self) -> None:
        assert cli.flake8_args({"show-source": False}) == []

    def test_underscores_become_dashes(self) -> None:
        assert cli.flake8_args({"max_complexity": 5}) == [
            "--max-complexity=5"
        ]

    def test_empty(self) -> None:
        assert cli.flake8_args({}) == []


# --------------------------------------------------------------------------
# build_checks
# --------------------------------------------------------------------------

class TestBuildChecks:
    def build(
        self,
        pretty: bool = False,
        extra: dict[str, list[str]] | None = None,
        color: bool = False,
    ) -> dict[str, list[str]]:
        return dict(cli.build_checks(["t.py"], color, pretty, extra or {}))

    def test_names_and_order(self) -> None:
        names = [n for n, _ in cli.build_checks(["."], False, False, {})]
        assert names == ["Flake8", "Mypy", "Ruff", "Ruff - Docstrings"]

    def test_targets_come_last(self) -> None:
        for cmd in self.build(extra={"ruff": ["--x"]}).values():
            assert cmd[-1] == "t.py"

    def test_default_is_not_pretty(self) -> None:
        checks = self.build()
        assert "--show-source" not in checks["Flake8"]
        assert "--pretty" not in checks["Mypy"]
        assert "--output-format=concise" in checks["Ruff"]
        assert "--output-format=concise" in checks["Ruff - Docstrings"]

    def test_pretty(self) -> None:
        checks = self.build(pretty=True)
        assert "--show-source" in checks["Flake8"]
        assert "--pretty" in checks["Mypy"]
        assert "--output-format=full" in checks["Ruff"]
        assert "--output-format=full" in checks["Ruff - Docstrings"]

    def test_pretty_flags_do_not_leak_between_tools(self) -> None:
        checks = self.build(pretty=True)
        assert "--pretty" not in checks["Flake8"]
        assert "--show-source" not in checks["Mypy"]
        assert "--show-source" not in checks["Ruff"]

    def test_color_modes(self) -> None:
        on = self.build(color=True)
        off = self.build(color=False)
        assert on["Flake8"][on["Flake8"].index("--color") + 1] == "always"
        assert off["Flake8"][off["Flake8"].index("--color") + 1] == "never"
        assert on["Ruff"][on["Ruff"].index("--color") + 1] == "always"

    def test_user_args_are_applied_to_their_tool_only(self) -> None:
        checks = self.build(
            extra={
                "flake8": ["--max-complexity=10"],
                "mypy": ["--disallow-any-explicit"],
                "ruff": ["--extend-select=B"],
            }
        )
        assert "--max-complexity=10" in checks["Flake8"]
        assert "--disallow-any-explicit" in checks["Mypy"]
        assert "--extend-select=B" in checks["Ruff"]
        assert "--max-complexity=10" not in checks["Mypy"]
        assert "--extend-select=B" not in checks["Flake8"]

    def test_user_args_come_after_bundled_config(self) -> None:
        # later flags win, so users can override the bundled defaults
        cmd = self.build(extra={"ruff": ["--extend-select=B"]})["Ruff"]
        assert cmd.index("--config") < cmd.index("--extend-select=B")

    def test_docstring_check_ignores_user_args(self) -> None:
        checks = self.build(extra={"ruff": ["--extend-select=B"]})
        assert "--extend-select=B" not in checks["Ruff - Docstrings"]

    def test_docstring_check_is_isolated(self) -> None:
        cmd = self.build()["Ruff - Docstrings"]
        assert "--isolated" in cmd
        assert cmd[cmd.index("--select") + 1] == "D101,D102,D103"

    def test_tools_run_from_our_interpreter(self) -> None:
        for cmd in self.build().values():
            assert cmd[0] == sys.executable

    def test_bundled_config_is_used(self) -> None:
        checks = self.build()
        assert str(cli.CONFIG) in checks["Mypy"]
        assert str(cli.CONFIG) in checks["Ruff"]
        assert "--max-line-length=79" in checks["Flake8"]

    def test_flake8_ignores_other_config_files(self) -> None:
        cmd = self.build()["Flake8"]
        assert "--isolated" in cmd
        assert "--config" not in cmd

    def test_flake8_user_args_come_after_bundled_options(self) -> None:
        cmd = self.build(extra={"flake8": ["--max-line-length=100"]})["Flake8"]
        assert cmd.index("--max-line-length=79") < cmd.index(
            "--max-line-length=100"
        )

    def test_caches_go_to_the_project_cache_dir(self, repo: Path) -> None:
        checks = self.build()
        cache = repo / ".pyminette_cache"
        for name, sub in (("Mypy", "mypy"), ("Ruff", "ruff"),
                          ("Ruff - Docstrings", "ruff")):
            cmd = checks[name]
            assert cmd[cmd.index("--cache-dir") + 1] == str(cache / sub)

    def test_flake8_has_no_cache_option(self) -> None:
        assert "--cache-dir" not in self.build()["Flake8"]


# --------------------------------------------------------------------------
# project_python
# --------------------------------------------------------------------------

class TestProjectPython:
    def test_uses_virtual_env(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("VIRTUAL_ENV", "/some/venv")
        assert cli.project_python() == str(Path("/some/venv/bin/python"))

    def test_falls_back_without_virtual_env(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("VIRTUAL_ENV", raising=False)
        assert cli.project_python()


# --------------------------------------------------------------------------
# discover_files (subprocess is faked)
# --------------------------------------------------------------------------

class TestDiscoverFiles:
    CMD = ["py", "-m", "ruff", "check", "--color", "always", "."]

    def fake_run(
        self,
        monkeypatch: pytest.MonkeyPatch,
        stdout: str,
        returncode: int = 0,
    ) -> list[list[str]]:
        seen: list[list[str]] = []

        def run(cmd: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
            seen.append(cmd)
            return subprocess.CompletedProcess(cmd, returncode, stdout, "")

        monkeypatch.setattr(subprocess, "run", run)
        return seen

    def test_adds_show_files_right_after_check(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen = self.fake_run(monkeypatch, "")
        cli.discover_files(self.CMD, {})
        assert seen == [
            ["py", "-m", "ruff", "check", "--show-files",
             "--color", "always", "."]
        ]

    def test_does_not_modify_the_given_command(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.fake_run(monkeypatch, "")
        cmd = list(self.CMD)
        cli.discover_files(cmd, {})
        assert cmd == self.CMD

    def test_keeps_only_python_files(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.fake_run(monkeypatch, "/r/a.py\n/r/b.pyi\n/r/c.ipynb\n")
        assert cli.discover_files(self.CMD, {}) == [
            Path("/r/a.py"), Path("/r/b.pyi"),
        ]

    def test_strips_color_codes(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.fake_run(monkeypatch, "\033[1m/r/a.py\033[0m\n")
        assert cli.discover_files(self.CMD, {}) == [Path("/r/a.py")]

    def test_no_files_is_an_empty_list(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.fake_run(monkeypatch, "")
        assert cli.discover_files(self.CMD, {}) == []

    def test_ruff_error_means_unknown(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.fake_run(monkeypatch, "/r/a.py\n", returncode=2)
        assert cli.discover_files(self.CMD, {}) is None


# --------------------------------------------------------------------------
# files_in_output
# --------------------------------------------------------------------------

class TestFilesInOutput:
    def test_flake8_format(self, repo: Path) -> None:
        out = "./a.py:1:1: F401 'os' imported but unused\n"
        assert cli.files_in_output(out) == {(repo / "a.py").resolve()}

    def test_mypy_format(self, repo: Path) -> None:
        out = "sub/b.py:2: error: Incompatible types  [assignment]\n"
        assert cli.files_in_output(out) == {(repo / "sub/b.py").resolve()}

    def test_ruff_full_format(self, repo: Path) -> None:
        out = "I001 [*] Import block is un-sorted\n --> c.py:1:1\n  |\n"
        assert cli.files_in_output(out) == {(repo / "c.py").resolve()}

    def test_stubs(self, repo: Path) -> None:
        assert cli.files_in_output("d.pyi:3: error: x\n") == {
            (repo / "d.pyi").resolve()
        }

    def test_color_codes_are_ignored(self, repo: Path) -> None:
        out = "\033[1ma.py\033[0m\033[36m:\033[0m1\033[36m:\033[0m1: E1\n"
        assert cli.files_in_output(out) == {(repo / "a.py").resolve()}

    def test_same_name_in_other_directory_is_distinct(
        self, repo: Path
    ) -> None:
        out = "pkg/a.py:1:1: F401\n"
        assert (repo / "a.py").resolve() not in cli.files_in_output(out)

    def test_lines_without_location(self, repo: Path) -> None:
        out = "Found 1 error in 1 file (checked 2 source files)\n"
        assert cli.files_in_output(out) == set()


# --------------------------------------------------------------------------
# run_checks (tools are faked)
# --------------------------------------------------------------------------

class TestRunChecks:
    def test_runs_the_three_checks(
        self, repo: Path, fake: FakeRunCheck
    ) -> None:
        assert cli.run_checks(["x"], False, False) == 0
        assert fake.names == ["Flake8", "Mypy", "Ruff"]

    def test_docstring_mode_runs_only_docstrings(
        self, repo: Path, fake: FakeRunCheck
    ) -> None:
        assert cli.run_checks(["x"], True, False) == 0
        assert fake.names == ["Ruff - Docstrings"]

    def test_failure_gives_exit_code_1_but_runs_everything(
        self,
        repo: Path,
        discovered: FakeDiscover,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        recorder = FakeRunCheck(failing=("Flake8",))
        monkeypatch.setattr(cli, "run_check", recorder)
        assert cli.run_checks(["x"], False, False) == 1
        assert recorder.names == ["Flake8", "Mypy", "Ruff"]

    def test_pretty_is_forwarded(
        self, repo: Path, fake: FakeRunCheck
    ) -> None:
        cli.run_checks(["x"], False, True)
        assert "--show-source" in fake.cmd("Flake8")

    def test_verbose_and_files_are_forwarded(
        self, repo: Path, fake: FakeRunCheck, discovered: FakeDiscover
    ) -> None:
        cli.run_checks(["x"], False, False, True)
        assert fake.verbose is True
        assert fake.files == discovered.files

    def test_not_verbose_by_default(
        self, repo: Path, fake: FakeRunCheck
    ) -> None:
        cli.run_checks(["x"], False, False)
        assert fake.verbose is False

    def test_nothing_to_check_skips_every_tool(
        self,
        repo: Path,
        fake: FakeRunCheck,
        discovered: FakeDiscover,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        discovered.files = []
        assert cli.run_checks(["src"], False, False) == 0
        assert fake.calls == []
        assert "Nothing to check" in capsys.readouterr().out

    def test_nothing_to_check_in_docstring_mode(
        self, repo: Path, fake: FakeRunCheck, discovered: FakeDiscover
    ) -> None:
        discovered.files = []
        assert cli.run_checks(["src"], True, False) == 0
        assert fake.calls == []

    def test_unknown_files_still_runs_the_checks(
        self, repo: Path, fake: FakeRunCheck, discovered: FakeDiscover
    ) -> None:
        discovered.files = None
        assert cli.run_checks(["x"], False, False) == 0
        assert fake.names == ["Flake8", "Mypy", "Ruff"]
        assert fake.files is None

    def test_discovery_uses_the_ruff_check_command(
        self, repo: Path, fake: FakeRunCheck, discovered: FakeDiscover
    ) -> None:
        write_global('[ruff]\nargs = ["--extend-exclude=build"]\n')
        cli.run_checks(["x"], False, False)
        assert discovered.cmds == [fake.cmd("Ruff")]
        assert "--extend-exclude=build" in discovered.cmds[0]

    def test_docstring_discovery_uses_the_docstring_command(
        self, repo: Path, fake: FakeRunCheck, discovered: FakeDiscover
    ) -> None:
        cli.run_checks(["x"], True, False)
        assert discovered.cmds == [fake.cmd("Ruff - Docstrings")]

    def test_no_config_means_no_message(
        self,
        repo: Path,
        fake: FakeRunCheck,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        cli.run_checks(["x"], False, False)
        assert "custom rules" not in capsys.readouterr().out

    def test_global_config_is_applied(
        self,
        repo: Path,
        fake: FakeRunCheck,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        path = write_global('[ruff]\nargs = ["--extend-select=B"]\n')
        cli.run_checks(["x"], False, False)
        assert "--extend-select=B" in fake.cmd("Ruff")
        assert f"Using custom rules from {path}" in capsys.readouterr().out

    def test_project_config_is_applied(
        self, repo: Path, fake: FakeRunCheck
    ) -> None:
        (repo / ".pyminette.toml").write_text(
            '[mypy]\nargs = ["--disallow-any-explicit"]\n'
        )
        cli.run_checks(["x"], False, False)
        assert "--disallow-any-explicit" in fake.cmd("Mypy")

    def test_project_config_is_applied_from_subdirectory(
        self, repo: Path, fake: FakeRunCheck
    ) -> None:
        (repo / ".pyminette.toml").write_text(
            '[mypy]\nargs = ["--disallow-any-explicit"]\n'
        )
        sub = repo / "src"
        sub.mkdir()
        os.chdir(sub)
        cli.run_checks(["x"], False, False)
        assert "--disallow-any-explicit" in fake.cmd("Mypy")

    def test_project_args_come_after_global_args(
        self, repo: Path, fake: FakeRunCheck
    ) -> None:
        write_global('[mypy]\nargs = ["--from-global"]\n')
        (repo / ".pyminette.toml").write_text(
            '[mypy]\nargs = ["--from-project"]\n'
        )
        cli.run_checks(["x"], False, False)
        cmd = fake.cmd("Mypy")
        assert cmd.index("--from-global") < cmd.index("--from-project")

    def test_flake8_lists_from_both_files_are_merged(
        self, repo: Path, fake: FakeRunCheck
    ) -> None:
        write_global('[flake8]\nargs = ["--extend-ignore=F401"]\n')
        (repo / ".pyminette.toml").write_text(
            '[flake8]\nargs = ["--extend-ignore", "W291"]\n'
        )
        cli.run_checks(["x"], False, False)
        cmd = fake.cmd("Flake8")
        assert cmd.count("--extend-ignore=F401,W291") == 1
        assert "--extend-ignore=F401" not in cmd

    def test_docstring_mode_ignores_custom_config(
        self,
        repo: Path,
        fake: FakeRunCheck,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        write_global('[ruff]\nargs = ["--extend-select=B"]\n')
        cli.run_checks(["x"], True, False)
        assert "--extend-select=B" not in fake.cmd("Ruff - Docstrings")
        assert "custom rules" not in capsys.readouterr().out

    def test_invalid_config_aborts_with_code_2(
        self,
        repo: Path,
        fake: FakeRunCheck,
        discovered: FakeDiscover,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        (repo / ".pyminette.toml").write_text('[black]\nargs = []\n')
        assert cli.run_checks(["x"], False, False) == 2
        assert fake.calls == []
        assert discovered.cmds == []
        err = capsys.readouterr().err
        assert "pyminette: error" in err
        assert ".pyminette.toml" in err

    def test_broken_toml_aborts_with_code_2(
        self, repo: Path, fake: FakeRunCheck
    ) -> None:
        write_global("[flake8\n")
        assert cli.run_checks(["x"], False, False) == 2
        assert fake.calls == []

    def test_mypy_force_color_only_with_color(
        self,
        repo: Path,
        discovered: FakeDiscover,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        seen: list[dict[str, str]] = []

        def spy(name: str, cmd: list[str], env: dict[str, str], style: Any,
                *_: Any) -> bool:
            seen.append(env)
            return True

        monkeypatch.setattr(cli, "run_check", spy)
        monkeypatch.setattr(cli, "color_enabled", lambda: True)
        cli.run_checks(["x"], False, False)
        assert seen[0]["MYPY_FORCE_COLOR"] == "1"


# --------------------------------------------------------------------------
# run_check and color handling
# --------------------------------------------------------------------------

class TestRunCheck:
    def run(
        self,
        code: str,
        files: list[Path] | None = None,
        verbose: bool = False,
    ) -> bool:
        return cli.run_check(
            "Demo", [sys.executable, "-c", code], os.environ.copy(),
            cli.Style(False), files, verbose,
        )

    def test_success(self, capsys: pytest.CaptureFixture[str]) -> None:
        ok = cli.run_check(
            "Demo", [sys.executable, "-c", "pass"], os.environ.copy(),
            cli.Style(False),
        )
        assert ok
        assert capsys.readouterr().out == "✓ Demo OK\n"

    def test_failure_prints_tool_output(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code = "import sys; print('boom'); sys.exit(1)"
        assert not self.run(code)
        out = capsys.readouterr().out
        assert "✗ Demo failed" in out
        assert "boom" in out

    def test_stderr_is_captured_too(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code = "import sys; print('oops', file=sys.stderr); sys.exit(1)"
        self.run(code)
        assert "oops" in capsys.readouterr().out

    def test_mypy_with_nothing_left_is_skipped(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code = (
            "import sys; print(\"There are no .py[i] files in directory "
            "'.'\"); sys.exit(2)"
        )
        assert self.run(code)
        out = capsys.readouterr().out
        assert "Demo skipped (nothing to check)" in out
        assert "failed" not in out

    def test_other_exit_code_2_still_fails(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert not self.run("import sys; print('usage'); sys.exit(2)")
        assert "✗ Demo failed" in capsys.readouterr().out


class TestRunCheckVerbose:
    FILES = [Path("a.py"), Path("sub/b.py")]

    def run(self, code: str, verbose: bool = True) -> bool:
        return cli.run_check(
            "Demo", [sys.executable, "-c", code], os.environ.copy(),
            cli.Style(False), self.FILES, verbose,
        )

    def test_success_lists_every_file(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert self.run("pass")
        assert capsys.readouterr().out == (
            "✓ Demo OK\n"
            "    ✓ a.py\n"
            "    ✓ sub/b.py\n"
        )

    def test_failure_marks_the_failing_file(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code = "import sys; print('sub/b.py:3: error: boom'); sys.exit(1)"
        assert not self.run(code)
        out = capsys.readouterr().out
        assert out == (
            "✗ Demo failed\n"
            "    ✓ a.py\n"
            "    ✗ sub/b.py\n"
            "sub/b.py:3: error: boom\n"
        )

    def test_failure_without_a_location_lists_nothing(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code = "import sys; print('bad config'); sys.exit(1)"
        self.run(code)
        out = capsys.readouterr().out
        assert "✓ a.py" not in out
        assert "bad config" in out

    def test_error_in_an_unlisted_file_lists_nothing(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code = "import sys; print('dep.py:1: error: x'); sys.exit(1)"
        self.run(code)
        assert "✓ a.py" not in capsys.readouterr().out

    def test_not_verbose_lists_nothing(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.run("pass", verbose=False)
        assert capsys.readouterr().out == "✓ Demo OK\n"

    def test_verbose_without_known_files_lists_nothing(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        cli.run_check(
            "Demo", [sys.executable, "-c", "pass"], os.environ.copy(),
            cli.Style(False), None, True,
        )
        assert capsys.readouterr().out == "✓ Demo OK\n"


class TestColor:
    def test_style_disabled_is_empty(self) -> None:
        style = cli.Style(False)
        assert (style.green, style.red, style.bold, style.reset) == (
            "", "", "", ""
        )

    def test_style_enabled_has_codes(self) -> None:
        style = cli.Style(True)
        assert style.green.startswith("\033[")
        assert style.reset == "\033[0m"

    def test_mark(self) -> None:
        assert cli.Style(False).mark(True) == "✓"
        assert cli.Style(False).mark(False) == "✗"
        assert cli.Style(True).mark(True) == "\033[32m✓\033[0m"
        assert cli.Style(True).mark(False) == "\033[31m✗\033[0m"

    def test_no_color_env_disables(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
        assert cli.color_enabled()
        monkeypatch.setenv("NO_COLOR", "1")
        assert not cli.color_enabled()

    def test_not_a_tty_disables(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(sys.stdout, "isatty", lambda: False)
        assert not cli.color_enabled()


# --------------------------------------------------------------------------
# edit_config
# --------------------------------------------------------------------------

class TestEditConfig:
    @pytest.fixture(autouse=True)
    def editor(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("VISUAL", raising=False)
        monkeypatch.setenv("EDITOR", "true")  # exits immediately

    def test_creates_a_valid_template(self) -> None:
        path = cli.user_config_path()
        assert cli.edit_config(path) == 0
        assert path.is_file()
        assert cli.load_user_args(path) == {
            "flake8": [], "mypy": [], "ruff": [],
        }

    def test_does_not_overwrite_existing_file(self) -> None:
        path = write_global('[ruff]\nargs = ["--extend-select=B"]\n')
        assert cli.edit_config(path) == 0
        assert "--extend-select=B" in path.read_text()

    def test_visual_beats_editor(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("VISUAL", "true")
        monkeypatch.setenv("EDITOR", "definitely-not-an-editor")
        assert cli.edit_config(cli.user_config_path()) == 0

    def test_editor_with_arguments(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen: list[list[str]] = []

        def fake_run(cmd: list[str], **_: Any) -> None:
            seen.append(cmd)

        monkeypatch.setenv("EDITOR", "code --wait")
        monkeypatch.setattr(subprocess, "run", fake_run)
        path = cli.user_config_path()
        cli.edit_config(path)
        assert seen == [["code", "--wait", str(path)]]

    def test_missing_editor_is_an_error(
        self, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setenv("EDITOR", "definitely-not-an-editor")
        assert cli.edit_config(cli.user_config_path()) == 1
        assert "pyminette: error" in capsys.readouterr().err

    def test_editor_failure_is_an_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("EDITOR", "false")
        assert cli.edit_config(cli.user_config_path()) == 1

    def test_invalid_content_after_editing_is_reported(
        self, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        def fake_run(cmd: list[str], **_: Any) -> None:
            Path(cmd[-1]).write_text("[nope]\n")

        monkeypatch.setattr(subprocess, "run", fake_run)
        assert cli.edit_config(cli.user_config_path()) == 1
        assert "unknown section 'nope'" in capsys.readouterr().err

    def test_main_dash_e_edits_global_config(self) -> None:
        assert cli.main(["-e"]) == 0
        assert cli.user_config_path().is_file()

    def test_main_dash_el_edits_project_config(self, repo: Path) -> None:
        assert cli.main(["-el"]) == 0
        assert (repo / ".pyminette.toml").is_file()
        assert not cli.user_config_path().exists()


# --------------------------------------------------------------------------
# Cache cleaning
# --------------------------------------------------------------------------

class TestCleanCache:
    def make_cache(self, root: Path) -> Path:
        cache = root / ".pyminette_cache"
        (cache / "mypy" / "3.12").mkdir(parents=True)
        (cache / "ruff").mkdir()
        (cache / "mypy" / "3.12" / "x.json").write_text("{}")
        return cache

    def test_removes_the_cache(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        cache = self.make_cache(repo)
        assert cli.clean_cache() == 0
        assert not cache.exists()
        assert "Removed cache" in capsys.readouterr().out

    def test_removes_the_root_cache_from_a_subdirectory(
        self, repo: Path
    ) -> None:
        cache = self.make_cache(repo)
        sub = repo / "src"
        sub.mkdir()
        os.chdir(sub)
        assert cli.clean_cache() == 0
        assert not cache.exists()

    def test_leaves_everything_else_alone(self, repo: Path) -> None:
        self.make_cache(repo)
        (repo / ".mypy_cache").mkdir()  # the user's own mypy runs
        (repo / "a.py").write_text("")
        cli.clean_cache()
        assert (repo / ".mypy_cache").is_dir()
        assert (repo / "a.py").is_file()

    def test_without_cache(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert cli.clean_cache() == 0
        assert "no cache" in capsys.readouterr().out

    def test_error_is_reported(
        self,
        repo: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        self.make_cache(repo)

        def fail(path: Any) -> None:
            raise PermissionError("denied")

        monkeypatch.setattr(shutil, "rmtree", fail)
        assert cli.clean_cache() == 1
        assert "pyminette: error: denied" in capsys.readouterr().err

    def test_main_routes_dash_c(self, repo: Path) -> None:
        cache = self.make_cache(repo)
        assert cli.main(["-c"]) == 0
        assert not cache.exists()

    def test_clean_does_not_run_checks(
        self, repo: Path, fake: FakeRunCheck
    ) -> None:
        cli.main(["--clean"])
        assert fake.calls == []


# --------------------------------------------------------------------------
# .gitignore
# --------------------------------------------------------------------------

class TestGitignore:
    def gitignore(self, repo: Path) -> Path:
        return repo / ".gitignore"

    def test_creates_gitignore(self, repo: Path) -> None:
        assert cli.add_to_gitignore() == 0
        assert self.gitignore(repo).read_text() == "/.pyminette_cache/\n"

    def test_appends_to_existing(self, repo: Path) -> None:
        self.gitignore(repo).write_text("*.pyc\n")
        cli.add_to_gitignore()
        assert self.gitignore(repo).read_text() == (
            "*.pyc\n/.pyminette_cache/\n"
        )

    def test_adds_missing_final_newline_first(self, repo: Path) -> None:
        self.gitignore(repo).write_text("*.pyc")
        cli.add_to_gitignore()
        assert self.gitignore(repo).read_text() == (
            "*.pyc\n/.pyminette_cache/\n"
        )

    def test_is_idempotent(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        cli.add_to_gitignore()
        capsys.readouterr()
        assert cli.add_to_gitignore() == 0
        assert self.gitignore(repo).read_text() == "/.pyminette_cache/\n"
        assert "already in" in capsys.readouterr().out

    @pytest.mark.parametrize(
        "line",
        [".pyminette_cache", ".pyminette_cache/", "/.pyminette_cache",
         "  /.pyminette_cache/  "],
    )
    def test_existing_variants_count_as_present(
        self, repo: Path, line: str
    ) -> None:
        self.gitignore(repo).write_text(f"{line}\n")
        cli.add_to_gitignore()
        assert self.gitignore(repo).read_text() == f"{line}\n"

    def test_similar_names_do_not_count(self, repo: Path) -> None:
        self.gitignore(repo).write_text(".pyminette_cache_old/\n")
        cli.add_to_gitignore()
        assert "/.pyminette_cache/\n" in self.gitignore(repo).read_text()

    def test_keeps_crlf_line_endings(self, repo: Path) -> None:
        self.gitignore(repo).write_bytes(b"*.pyc\r\n")
        cli.add_to_gitignore()
        assert self.gitignore(repo).read_bytes() == (
            b"*.pyc\r\n/.pyminette_cache/\r\n"
        )

    def test_goes_to_repo_root_from_subdirectory(self, repo: Path) -> None:
        sub = repo / "src"
        sub.mkdir()
        os.chdir(sub)
        cli.add_to_gitignore()
        assert self.gitignore(repo).is_file()
        assert not (sub / ".gitignore").exists()

    def test_remove_keeps_other_lines(self, repo: Path) -> None:
        self.gitignore(repo).write_text(
            "*.pyc\n/.pyminette_cache/\nbuild/\n"
        )
        assert cli.remove_from_gitignore() == 0
        assert self.gitignore(repo).read_text() == "*.pyc\nbuild/\n"

    def test_remove_handles_every_variant(self, repo: Path) -> None:
        self.gitignore(repo).write_text(
            "*.pyc\n.pyminette_cache\n/.pyminette_cache/\n"
        )
        cli.remove_from_gitignore()
        assert self.gitignore(repo).read_text() == "*.pyc\n"

    def test_remove_deletes_a_gitignore_left_empty(self, repo: Path) -> None:
        cli.add_to_gitignore()
        cli.remove_from_gitignore()
        assert not self.gitignore(repo).exists()

    def test_remove_keeps_crlf_line_endings(self, repo: Path) -> None:
        self.gitignore(repo).write_bytes(
            b"*.pyc\r\n/.pyminette_cache/\r\nbuild/\r\n"
        )
        cli.remove_from_gitignore()
        assert self.gitignore(repo).read_bytes() == b"*.pyc\r\nbuild/\r\n"

    def test_remove_when_absent(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.gitignore(repo).write_text("*.pyc\n")
        assert cli.remove_from_gitignore() == 0
        assert self.gitignore(repo).read_text() == "*.pyc\n"
        assert "is not in" in capsys.readouterr().out

    def test_remove_without_gitignore(self, repo: Path) -> None:
        assert cli.remove_from_gitignore() == 0
        assert not self.gitignore(repo).exists()

    def test_outside_a_repo(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        plain = tmp_path / "plain"
        plain.mkdir()
        monkeypatch.chdir(plain)
        if any((p / ".git").exists() for p in plain.parents):
            pytest.skip("tmp directory is inside a git repository")
        assert cli.add_to_gitignore() == 1
        assert cli.remove_from_gitignore() == 1
        assert not (plain / ".gitignore").exists()
        assert "not inside a Git repository" in capsys.readouterr().err

    def test_main_routes_flags(self, repo: Path) -> None:
        assert cli.main(["-gi"]) == 0
        assert self.gitignore(repo).is_file()
        assert cli.main(["-ugi"]) == 0
        assert not self.gitignore(repo).exists()


# --------------------------------------------------------------------------
# Pre-commit hook
# --------------------------------------------------------------------------

class TestPreCommitHook:
    def hook(self, repo: Path) -> Path:
        return repo / ".git" / "hooks" / "pre-commit"

    def test_install_creates_executable_hook(self, git_repo: Path) -> None:
        assert cli.install_pre_commit() == 0
        hook = self.hook(git_repo)
        assert hook.is_file()
        assert os.access(hook, os.X_OK)
        text = hook.read_text()
        assert text.startswith("#!/usr/bin/env bash")
        assert cli.HOOK_MARKER in text

    def test_install_twice_is_fine(self, git_repo: Path) -> None:
        assert cli.install_pre_commit() == 0
        assert cli.install_pre_commit() == 0

    def test_install_refuses_to_overwrite_foreign_hook(
        self, git_repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        hook = self.hook(git_repo)
        hook.parent.mkdir(parents=True, exist_ok=True)
        hook.write_text("#!/bin/sh\necho mine\n")
        assert cli.install_pre_commit() == 1
        assert hook.read_text() == "#!/bin/sh\necho mine\n"
        assert "wasn't created by pyminette" in capsys.readouterr().err

    def test_uninstall_removes_hook(self, git_repo: Path) -> None:
        cli.install_pre_commit()
        assert cli.uninstall_pre_commit() == 0
        assert not self.hook(git_repo).exists()

    def test_uninstall_without_hook(
        self, git_repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert cli.uninstall_pre_commit() == 0
        assert "no pre-commit hook installed" in capsys.readouterr().out

    def test_uninstall_refuses_to_remove_foreign_hook(
        self, git_repo: Path
    ) -> None:
        hook = self.hook(git_repo)
        hook.parent.mkdir(parents=True, exist_ok=True)
        hook.write_text("#!/bin/sh\necho mine\n")
        assert cli.uninstall_pre_commit() == 1
        assert hook.exists()

    def test_outside_a_repo(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        plain = tmp_path / "plain"
        plain.mkdir()
        monkeypatch.chdir(plain)
        monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
        assert cli.install_pre_commit() == 1
        assert cli.uninstall_pre_commit() == 1
        assert "not inside a Git repository" in capsys.readouterr().err

    def test_main_routes_flags(self, git_repo: Path) -> None:
        assert cli.main(["-pc"]) == 0
        assert self.hook(git_repo).exists()
        assert cli.main(["-upc"]) == 0
        assert not self.hook(git_repo).exists()


# --------------------------------------------------------------------------
# Argument parsing
# --------------------------------------------------------------------------

class TestParser:
    def parse(self, *argv: str) -> Any:
        return cli.build_parser().parse_args(list(argv))

    def test_defaults(self) -> None:
        args = self.parse()
        assert not any(
            (args.pre_commit, args.uninstall_pre_commit, args.edit_config,
             args.edit_local_config, args.docstring, args.pretty,
             args.verbose, args.clean, args.gitignore,
             args.uninstall_gitignore)
        )
        assert args.targets == []

    @pytest.mark.parametrize(
        ("flag", "dest"),
        [
            ("-p", "pretty"), ("--pretty", "pretty"),
            ("-d", "docstring"), ("--docstring", "docstring"),
            ("-v", "verbose"), ("--verbose", "verbose"),
            ("-pc", "pre_commit"), ("--pre-commit", "pre_commit"),
            ("-upc", "uninstall_pre_commit"),
            ("--uninstall-pre-commit", "uninstall_pre_commit"),
            ("-e", "edit_config"), ("--edit-config", "edit_config"),
            ("-el", "edit_local_config"),
            ("--edit-local-config", "edit_local_config"),
            ("-c", "clean"), ("--clean", "clean"),
            ("-gi", "gitignore"), ("--gitignore", "gitignore"),
            ("-ugi", "uninstall_gitignore"),
            ("--uninstall-gitignore", "uninstall_gitignore"),
        ],
    )
    def test_flags(self, flag: str, dest: str) -> None:
        assert getattr(self.parse(flag), dest) is True

    def test_dash_pc_is_not_dash_p_dash_c(self) -> None:
        args = self.parse("-pc")
        assert args.pre_commit and not args.pretty and not args.clean

    def test_dash_upc_is_not_dash_c(self) -> None:
        args = self.parse("-upc")
        assert args.uninstall_pre_commit and not args.clean

    def test_combined_short_flags(self) -> None:
        args = self.parse("-pd")
        assert args.pretty and args.docstring

    def test_verbose_combines_with_other_short_flags(self) -> None:
        args = self.parse("-vp")
        assert args.verbose and args.pretty

    def test_lowercase_v_is_not_version(self) -> None:
        assert self.parse("-v").verbose

    def test_targets(self) -> None:
        assert self.parse("a.py", "src/").targets == ["a.py", "src/"]

    def test_flags_and_targets_mix(self) -> None:
        args = self.parse("-p", "a.py")
        assert args.pretty and args.targets == ["a.py"]

    @pytest.mark.parametrize(
        "pair",
        [("-pc", "-upc"), ("-pc", "-e"), ("-e", "-el"), ("-upc", "-el"),
         ("-c", "-pc"), ("-c", "-gi"), ("-gi", "-ugi"), ("-ugi", "-e")],
    )
    def test_actions_are_mutually_exclusive(
        self, pair: tuple[str, str]
    ) -> None:
        with pytest.raises(SystemExit) as exc:
            self.parse(*pair)
        assert exc.value.code == 2

    def test_unknown_option(self) -> None:
        with pytest.raises(SystemExit):
            self.parse("--nope")

    def test_version(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit) as exc:
            self.parse("-V")
        assert exc.value.code == 0
        assert capsys.readouterr().out.startswith("pyminette ")

    def test_help_mentions_every_option_and_config_paths(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit):
            self.parse("-h")
        out = capsys.readouterr().out
        for text in ("--pretty", "--docstring", "--verbose", "--edit-config",
                     "--edit-local-config", "--clean", "--gitignore",
                     "--uninstall-gitignore", ".pyminette.toml",
                     ".pyminette_cache", str(cli.user_config_path())):
            assert text in out


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

class TestMain:
    def test_defaults_to_current_directory(
        self, repo: Path, fake: FakeRunCheck
    ) -> None:
        assert cli.main([]) == 0
        assert fake.cmd("Flake8")[-1] == "."

    def test_targets_are_forwarded(
        self, repo: Path, fake: FakeRunCheck
    ) -> None:
        cli.main(["a.py", "b.py"])
        assert fake.cmd("Ruff")[-2:] == ["a.py", "b.py"]

    def test_pretty_and_docstring_combine(
        self, repo: Path, fake: FakeRunCheck
    ) -> None:
        cli.main(["-pd", "."])
        assert fake.names == ["Ruff - Docstrings"]
        assert "--output-format=full" in fake.cmd("Ruff - Docstrings")

    def test_verbose_is_forwarded(
        self, repo: Path, fake: FakeRunCheck
    ) -> None:
        cli.main(["-v"])
        assert fake.verbose is True

    def test_nothing_to_check_exits_0(
        self, repo: Path, fake: FakeRunCheck, discovered: FakeDiscover
    ) -> None:
        discovered.files = []
        assert cli.main([]) == 0
        assert fake.calls == []


# --------------------------------------------------------------------------
# Integration: the real tools (slower; run with `pytest -m integration`)
# --------------------------------------------------------------------------

CLEAN = '''"""A clean module."""


def add(a: int, b: int) -> int:
    """Add two numbers."""
    return a + b
'''

DIRTY = '''import os


def peek(obj):
    return obj._secret
'''


@pytest.mark.integration
class TestRealTools:
    def test_clean_file_passes(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (repo / "ok.py").write_text(CLEAN)
        code = cli.main(["ok.py"])
        out = capsys.readouterr().out
        assert code == 0, out
        for name in ("Flake8", "Mypy", "Ruff"):
            assert f"{name}" in out and "OK" in out

    def test_dirty_file_fails(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (repo / "bad.py").write_text(DIRTY)
        assert cli.main(["bad.py"]) == 1
        out = capsys.readouterr().out
        assert "✗ Flake8 failed" in out
        assert "✗ Mypy failed" in out
        assert "✗ Ruff failed" in out
        assert "SLF001" in out

    def test_docstring_mode(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (repo / "nodoc.py").write_text("def f():\n    return 1\n")
        assert cli.main(["-d", "nodoc.py"]) == 1
        out = capsys.readouterr().out
        assert "D103" in out
        assert "Flake8" not in out

    def test_pretty_shows_source(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (repo / "bad.py").write_text(DIRTY)
        cli.main(["bad.py"])
        plain = capsys.readouterr().out
        cli.main(["-p", "bad.py"])
        pretty = capsys.readouterr().out
        assert len(pretty) > len(plain)
        assert "import os" in pretty
        assert "-->" in pretty  # ruff's full output format

    def test_custom_rule_makes_a_clean_file_fail(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        no_docstring = CLEAN.replace('"""A clean module."""\n', "")
        (repo / "ok.py").write_text(no_docstring)
        assert cli.main(["ok.py"]) == 0, capsys.readouterr().out
        (repo / ".pyminette.toml").write_text(
            '[ruff]\nargs = ["--extend-select=D100"]\n'
        )
        capsys.readouterr()
        assert cli.main(["ok.py"]) == 1
        assert "D100" in capsys.readouterr().out

    def test_caches_go_to_pyminette_cache(self, repo: Path) -> None:
        (repo / "ok.py").write_text(CLEAN)
        cli.main(["ok.py"])
        assert (repo / ".pyminette_cache" / "mypy").is_dir()
        assert (repo / ".pyminette_cache" / "ruff").is_dir()
        assert not (repo / ".mypy_cache").exists()
        assert not (repo / ".ruff_cache").exists()
        assert cli.main(["-c"]) == 0
        assert not (repo / ".pyminette_cache").exists()

    def test_bundled_flake8_options_apply(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        long_line = CLEAN + f"\nX = {'1' * 80}\n"
        (repo / "long.py").write_text(long_line)
        assert cli.main(["long.py"]) == 1
        assert "E501" in capsys.readouterr().out

    def test_hidden_directories_are_excluded(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (repo / "ok.py").write_text(CLEAN)
        (repo / ".venv").mkdir()
        (repo / ".venv" / "bad.py").write_text(DIRTY)
        code = cli.main([])
        assert code == 0, capsys.readouterr().out

    def test_folder_without_python_files(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (repo / "sub").mkdir()
        (repo / "sub" / "notes.txt").write_text("hello\n")
        assert cli.main([]) == 0
        out = capsys.readouterr().out
        assert "Nothing to check" in out
        assert "Mypy" not in out

    def test_folder_with_only_excluded_files(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (repo / "build").mkdir()
        (repo / "build" / "bad.py").write_text(DIRTY)
        (repo / ".pyminette.toml").write_text(
            '[ruff]\nargs = ["--extend-exclude=build"]\n'
        )
        assert cli.main([]) == 0
        assert "Nothing to check" in capsys.readouterr().out

    def test_verbose_lists_files(
        self, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (repo / "ok.py").write_text(CLEAN)
        (repo / "bad.py").write_text(DIRTY)
        assert cli.main(["-v"]) == 1
        out = capsys.readouterr().out
        assert "✗ bad.py" in out
        assert "✓ ok.py" in out
