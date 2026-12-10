"""Command-line interface for pyminette."""

from __future__ import annotations

import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from typing import Any

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

# one file for every tool; see the comment at its top for why it's named so
CONFIG = Path(__file__).parent / "config" / "pyproject.toml"
CACHE_DIR_NAME = ".pyminette_cache"
GITIGNORE_ENTRY = f"/{CACHE_DIR_NAME}/"
# lines that already ignore the cache, whichever way they're written
GITIGNORE_VARIANTS = {
    CACHE_DIR_NAME, f"{CACHE_DIR_NAME}/",
    f"/{CACHE_DIR_NAME}", f"/{CACHE_DIR_NAME}/",
}
TOOLS = ("flake8", "mypy", "ruff")
HOOK_MARKER = "# pyminette-managed-hook"
PROJECT_CONFIG_NAME = ".pyminette.toml"
# flake8 keeps only the last occurrence of these, so we merge them
FLAKE8_LISTS = ("--extend-select", "--extend-ignore")
PYTHON_SUFFIXES = (".py", ".pyi")
# mypy exits with 2 and this message when its excludes leave nothing
MYPY_NO_FILES = "There are no .py[i] files"
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
# "path/to/file.py:12" as printed by flake8, mypy and ruff
LOCATION_RE = re.compile(r"([^\s:]+\.pyi?):\d+")
CONFIG_TEMPLATE = """\
# Custom pyminette rules: extra command-line arguments for each tool.
# Uncomment the lines you want.

[flake8]
# args = ["--max-complexity=10"]

[mypy]
# args = ["--disallow-any-explicit"]

[ruff]
# args = ["--extend-select=B"]
"""


class Style:
    """ANSI escape codes, or empty strings when color is disabled."""

    def __init__(self, enabled: bool) -> None:
        self.green = "\033[32m" if enabled else ""
        self.red = "\033[31m" if enabled else ""
        self.bold = "\033[1m" if enabled else ""
        self.reset = "\033[0m" if enabled else ""

    def mark(self, ok: bool) -> str:
        """Green check mark or red cross."""
        if ok:
            return f"{self.green}✓{self.reset}"
        return f"{self.red}✗{self.reset}"


def color_enabled() -> bool:
    return sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def project_python() -> str:
    """Interpreter mypy should use to resolve the *project's* imports."""
    venv = os.environ.get("VIRTUAL_ENV")
    if venv:
        return str(Path(venv) / "bin" / "python")
    return shutil.which("python3") or sys.executable


# --------------------------------------------------------------------------
# User rules
# --------------------------------------------------------------------------

def user_config_path() -> Path:
    """Location of the user's config (honours XDG_CONFIG_HOME)."""
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "pyminette" / "custom_config.toml"


def git_root() -> Path | None:
    """Closest directory containing .git, if any."""
    cwd = Path.cwd()
    for directory in (cwd, *cwd.parents):
        if (directory / ".git").exists():
            return directory
    return None


def project_root() -> Path:
    """Closest directory containing .git, else the current directory."""
    return git_root() or Path.cwd()


def cache_root() -> Path:
    """Where mypy and ruff keep their caches for this project."""
    return project_root() / CACHE_DIR_NAME


def project_config_path() -> Path:
    """Nearest project config up to the repo root, or where to create it."""
    cwd = Path.cwd()
    root = project_root()
    for directory in (cwd, *cwd.parents):
        candidate = directory / PROJECT_CONFIG_NAME
        if candidate.is_file():
            return candidate
        if directory == root:
            break
    return root / PROJECT_CONFIG_NAME


def merge_flake8_lists(args: list[str]) -> list[str]:
    """Combine repeated list options into a single one each."""
    merged: dict[str, list[str]] = {}
    others: list[str] = []
    remaining = iter(args)
    for arg in remaining:
        option, equals, value = arg.partition("=")
        if option in FLAKE8_LISTS:
            if not equals:
                value = next(remaining, "")
            merged.setdefault(option, []).append(value)
        else:
            others.append(arg)
    return others + [f"{opt}={','.join(v)}" for opt, v in merged.items()]


def load_user_args(path: Path) -> dict[str, list[str]]:
    """Read the extra command-line arguments for each tool."""
    with path.open("rb") as file:
        data = tomllib.load(file)

    extra: dict[str, list[str]] = {}
    for tool, table in data.items():
        if tool not in TOOLS or not isinstance(table, dict):
            raise ValueError(f"unknown section '{tool}'")
        args = table.get("args", [])
        if set(table) - {"args"} or not isinstance(args, list) or not all(
            isinstance(arg, str) for arg in args
        ):
            raise ValueError(f"[{tool}] only accepts args = [\"...\"]")
        extra[tool] = args
    return extra


# --------------------------------------------------------------------------
# Bundled config
# --------------------------------------------------------------------------

def load_bundled_config() -> dict[str, Any]:
    """The [tool] table of the bundled config."""
    with CONFIG.open("rb") as file:
        tool: dict[str, Any] = tomllib.load(file)["tool"]
    return tool


def flake8_args(table: dict[str, Any]) -> list[str]:
    """Turn a [tool.flake8] table into command-line options."""
    args: list[str] = []
    for key, value in table.items():
        option = "--" + key.replace("_", "-")
        if isinstance(value, bool):
            if value:
                args.append(option)
        elif isinstance(value, list):
            args.append(f"{option}={','.join(map(str, value))}")
        else:
            args.append(f"{option}={value}")
    return args


# --------------------------------------------------------------------------
# Checks
# --------------------------------------------------------------------------

def build_checks(
    targets: list[str],
    color: bool,
    pretty: bool,
    extra: dict[str, list[str]],
) -> list[tuple[str, list[str]]]:
    mode = "always" if color else "never"
    py = sys.executable  # run tools from our own environment (pipx-safe)
    flake8_pretty = ["--show-source"] if pretty else []
    mypy_pretty = ["--pretty"] if pretty else []
    ruff_format = f"--output-format={'full' if pretty else 'concise'}"
    cache = cache_root()
    mypy_cache = ["--cache-dir", str(cache / "mypy")]
    ruff_cache = ["--cache-dir", str(cache / "ruff")]
    bundled = flake8_args(load_bundled_config().get("flake8", {}))
    return [
        (
            "Flake8",
            # --isolated: only our options, like --config did before
            [py, "-m", "flake8", "--color", mode, "--isolated",
             *bundled, *flake8_pretty, *extra.get("flake8", []), *targets],
        ),
        (
            "Mypy",
            [py, "-m", "mypy", "--config-file", str(CONFIG), *mypy_cache,
             "--python-executable", project_python(), *mypy_pretty,
             *extra.get("mypy", []), *targets],
        ),
        (
            "Ruff",
            [py, "-m", "ruff", "check", "--color", mode,
             "--config", str(CONFIG), *ruff_cache, ruff_format,
             *extra.get("ruff", []), *targets],
        ),
        (
            "Ruff - Docstrings",
            [py, "-m", "ruff", "check", "--color", mode, "--isolated",
             *ruff_cache, "--select", "D101,D102,D103", ruff_format,
             *targets],
        ),
    ]


def discover_files(
    ruff_cmd: list[str], env: dict[str, str]
) -> list[Path] | None:
    """Python files ruff would check (excludes applied), None if unknown."""
    cmd = list(ruff_cmd)
    cmd.insert(cmd.index("check") + 1, "--show-files")
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if proc.returncode != 0:
        return None  # bad args or the like: let the real checks report it
    lines = ANSI_RE.sub("", proc.stdout).splitlines()
    return [Path(line) for line in lines if line.endswith(PYTHON_SUFFIXES)]


def files_in_output(output: str) -> set[Path]:
    """Files mentioned in error locations of a tool's output."""
    clean = ANSI_RE.sub("", output)
    return {Path(match).resolve() for match in LOCATION_RE.findall(clean)}


def print_file_results(
    files: list[Path], failing: set[Path], style: Style
) -> None:
    for file in files:
        ok = file.resolve() not in failing
        print(f"    {style.mark(ok)} {os.path.relpath(file)}")


def run_check(
    name: str,
    cmd: list[str],
    env: dict[str, str],
    style: Style,
    files: list[Path] | None = None,
    verbose: bool = False,
) -> bool:
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=env,
    )
    output = proc.stdout
    if proc.returncode == 2 and MYPY_NO_FILES in output:
        # mypy's own excludes left nothing; flake8 and ruff just pass here
        print(f"- {style.bold}{name}{style.reset} skipped (nothing to check)")
        return True

    passed = proc.returncode == 0
    status = "OK" if passed else "failed"
    print(f"{style.mark(passed)} {style.bold}{name}{style.reset} {status}")

    if verbose and files:
        resolved = {file.resolve() for file in files}
        failing = set() if passed else files_in_output(output) & resolved
        # a failure we can't pin on a file (config error...) gets no list
        if passed or failing:
            print_file_results(files, failing, style)

    if not passed:
        print(output, end="")
    return passed


def run_checks(
    targets: list[str], docstring: bool, pretty: bool, verbose: bool = False
) -> int:
    color = color_enabled()
    style = Style(color)

    env = os.environ.copy()
    if color:
        env["MYPY_FORCE_COLOR"] = "1"  # mypy only reads this env var

    extra: dict[str, list[str]] = {}
    # global first, then project, so the project takes precedent on conflicts
    configs = [user_config_path(), project_config_path()]
    for config in [] if docstring else configs:
        if not config.is_file():
            continue
        try:
            loaded = load_user_args(config)
        except (OSError, ValueError) as error:
            print(f"pyminette: error: {config}: {error}", file=sys.stderr)
            return 2
        for tool, args in loaded.items():
            extra.setdefault(tool, []).extend(args)
        print(f"Using custom rules from {config}")
    if "flake8" in extra:
        extra["flake8"] = merge_flake8_lists(extra["flake8"])

    checks = build_checks(targets, color, pretty, extra)
    checks = checks[-1:] if docstring else checks[:-1]

    # ruff's file discovery, with the same config and args as its check
    ruff_cmd = next(cmd for name, cmd in checks if name.startswith("Ruff"))
    files = discover_files(ruff_cmd, env)
    if files == []:
        print(f"Nothing to check: no Python files in {' '.join(targets)}")
        return 0

    ok = True
    for name, cmd in checks:
        ok = run_check(name, cmd, env, style, files, verbose) and ok
    return 0 if ok else 1


def edit_config(config: Path) -> int:
    if not config.exists():
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(CONFIG_TEMPLATE)

    editor = os.environ.get("VISUAL") or os.environ.get("EDITOR")
    if not editor:
        editor = shutil.which("nano") or "vi"
    try:
        # shlex handles values with arguments, e.g. EDITOR="code --wait"
        subprocess.run([*shlex.split(editor), str(config)], check=True)
        load_user_args(config)
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"pyminette: error: {error} (config: {config})",
              file=sys.stderr)
        return 1
    except ValueError as error:
        print(f"pyminette: error: {config}: {error}", file=sys.stderr)
        return 1
    return 0


# --------------------------------------------------------------------------
# Cache and .gitignore
# --------------------------------------------------------------------------

def clean_cache() -> int:
    style = Style(color_enabled())
    cache = cache_root()
    if not cache.exists():
        print(f"pyminette: no cache at {cache}")
        return 0
    try:
        shutil.rmtree(cache)
    except OSError as error:
        print(f"pyminette: error: {error}", file=sys.stderr)
        return 1
    print(f"{style.mark(True)} Removed cache at "
          f"{style.bold}{cache}{style.reset}")
    return 0


def read_keeping_newlines(path: Path) -> str:
    """File content with its line endings untouched (CRLF stays CRLF)."""
    with path.open(encoding="utf-8", newline="") as file:
        return file.read()


def write_keeping_newlines(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        file.write(text)


def gitignore_path() -> Path | None:
    root = git_root()
    if root is None:
        print("pyminette: error: not inside a Git repository", file=sys.stderr)
        return None
    return root / ".gitignore"


def add_to_gitignore() -> int:
    style = Style(color_enabled())
    path = gitignore_path()
    if path is None:
        return 1

    text = read_keeping_newlines(path) if path.exists() else ""
    if any(line.strip() in GITIGNORE_VARIANTS for line in text.splitlines()):
        print(f"pyminette: {CACHE_DIR_NAME} is already in {path}")
        return 0

    newline = "\r\n" if "\r\n" in text else "\n"
    if text and not text.endswith(("\n", "\r")):
        text += newline
    write_keeping_newlines(path, text + GITIGNORE_ENTRY + newline)
    print(f"{style.mark(True)} Added {GITIGNORE_ENTRY} to "
          f"{style.bold}{path}{style.reset}")
    return 0


def remove_from_gitignore() -> int:
    style = Style(color_enabled())
    path = gitignore_path()
    if path is None:
        return 1

    lines = read_keeping_newlines(path).splitlines(keepends=True) \
        if path.exists() else []
    kept = [line for line in lines if line.strip() not in GITIGNORE_VARIANTS]
    if len(kept) == len(lines):
        print(f"pyminette: {CACHE_DIR_NAME} is not in {path}")
        return 0

    text = "".join(kept)
    if text.strip():
        write_keeping_newlines(path, text)
    else:
        path.unlink()  # nothing but our entry was in it
    print(f"{style.mark(True)} Removed {CACHE_DIR_NAME} from "
          f"{style.bold}{path}{style.reset}")
    return 0


# --------------------------------------------------------------------------
# Pre-commit hook
# --------------------------------------------------------------------------

def hook_path() -> Path | None:
    # --git-path honours core.hooksPath and worktrees
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--git-path", "hooks/pre-commit"],
            capture_output=True, text=True, check=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
    return Path(result.stdout.strip())


def install_pre_commit() -> int:
    style = Style(color_enabled())
    hook = hook_path()
    if hook is None:
        print("pyminette: error: not inside a Git repository", file=sys.stderr)
        return 1

    if hook.exists() and HOOK_MARKER not in hook.read_text():
        print(f"pyminette: error: {hook} already exists and wasn't "
              "created by pyminette", file=sys.stderr)
        return 1

    exe = shutil.which("pyminette") or f"{sys.executable} -m pyminette"
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text(
        "#!/usr/bin/env bash\n"
        f"{HOOK_MARKER}\n"
        f'exe="{exe}"\n'
        # fall back to PATH if the recorded path went stale
        # (venv rebuilt, etc.)
        '[ -x "${exe%% *}" ] || exe=$(command -v pyminette) || exit 0\n'
        "exec $exe\n"
    )
    hook.chmod(0o755)
    print(f"{style.mark(True)} Installed pre-commit hook at "
          f"{style.bold}{hook}{style.reset}")
    return 0


def uninstall_pre_commit() -> int:
    style = Style(color_enabled())
    hook = hook_path()
    if hook is None:
        print("pyminette: error: not inside a Git repository", file=sys.stderr)
        return 1

    if not hook.exists():
        print("pyminette: no pre-commit hook installed")
        return 0

    if HOOK_MARKER not in hook.read_text():
        print(f"pyminette: error: {hook} wasn't created by pyminette, "
              "not removing it", file=sys.stderr)
        return 1

    hook.unlink()
    print(f"{style.mark(True)} Removed pre-commit hook at "
          f"{style.bold}{hook}{style.reset}")
    return 0


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    description = (
        "Run Python 42-style checks on TARGET "
        "(default: current directory)."
    )
    parser = argparse.ArgumentParser(
        prog="pyminette",
        description=description,
        epilog=(
            "examples:\n"
            "  pyminette\n"
            "  pyminette src/\n"
            "  pyminette file_a.py ex*/*.py\n"
            "  pyminette -p src/\n"
            "  pyminette -v src/\n"
            "  pyminette -pc\n"
            "  pyminette --pre-commit\n"
            "  pyminette -upc\n"
            "  pyminette --uninstall-pre-commit\n"
            "  pyminette -d .\n"
            "  pyminette --docstring .\n"
            "  pyminette -e\n"
            "  pyminette -el\n"
            "  pyminette -c\n"
            "  pyminette -gi\n"
            "  pyminette -ugi\n"
            "\n"
            f"cache: <project root>/{CACHE_DIR_NAME}/  (-c removes it)\n"
            "\n"
            "custom rules:\n"
            f"  global:  {user_config_path()}  (-e)\n"
            f"  project: ./{PROJECT_CONFIG_NAME}  (-el)\n"
            "  both apply; the project one takes precedent on conflicts\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "-pc", "--pre-commit", action="store_true",
        help="install the pre-commit hook in this Git repo"
    )
    group.add_argument(
        "-upc", "--uninstall-pre-commit", action="store_true",
        help="remove the pre-commit hook from this Git repo"
    )
    group.add_argument(
        "-c", "--clean", action="store_true",
        help=f"remove this project's {CACHE_DIR_NAME} directory"
    )
    group.add_argument(
        "-gi", "--gitignore", action="store_true",
        help=f"add {CACHE_DIR_NAME} to this Git repo's .gitignore"
    )
    group.add_argument(
        "-ugi", "--uninstall-gitignore", action="store_true",
        help=f"remove {CACHE_DIR_NAME} from this Git repo's .gitignore"
    )
    group.add_argument(
        "-e", "--edit-config", action="store_true",
        help="edit your global custom rules"
    )
    group.add_argument(
        "-el", "--edit-local-config", action="store_true",
        help="edit this project's custom rules"
    )
    parser.add_argument(
        "-d", "--docstring", action="store_true",
        help="only check for docstrings in classes and functions"
    )
    parser.add_argument(
        "-p", "--pretty", action="store_true",
        help="show the offending source code with each error"
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true",
        help="list every checked file with its result for each check"
    )
    parser.add_argument(
        "-V", "--version", action="version",
        version=f"%(prog)s {version('pyminette')}"
    )
    parser.add_argument(
        "targets", nargs="*", metavar="TARGET",
        help="files or directories to check"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.pre_commit:
        return install_pre_commit()
    if args.uninstall_pre_commit:
        return uninstall_pre_commit()
    if args.clean:
        return clean_cache()
    if args.gitignore:
        return add_to_gitignore()
    if args.uninstall_gitignore:
        return remove_from_gitignore()
    if args.edit_config:
        return edit_config(user_config_path())
    if args.edit_local_config:
        return edit_config(project_config_path())

    return run_checks(
        args.targets or ["."], args.docstring, args.pretty, args.verbose
    )
