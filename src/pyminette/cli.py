"""Command-line interface for pyminette."""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

CONFIG_DIR = Path(__file__).parent / "config"
CONFIG_FLAKE8_MYPY = CONFIG_DIR / "pyminette.cfg"
CONFIG_RUFF = CONFIG_DIR / "pyminette_ruff.toml"
TOOLS = ("flake8", "mypy", "ruff")
HOOK_MARKER = "# pyminette-managed-hook"
PROJECT_CONFIG_NAME = ".pyminette.toml"
# flake8 keeps only the last occurrence of these, so we merge them
FLAKE8_LISTS = ("--extend-select", "--extend-ignore")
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


def project_root() -> Path:
    """Closest directory containing .git, else the current directory."""
    cwd = Path.cwd()
    for directory in (cwd, *cwd.parents):
        if (directory / ".git").exists():
            return directory
    return cwd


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
    return [
        (
            "Flake8",
            [py, "-m", "flake8", "--color", mode,
             "--config", str(CONFIG_FLAKE8_MYPY), *flake8_pretty,
             *extra.get("flake8", []), *targets],
        ),
        (
            "Mypy",
            [py, "-m", "mypy", "--config-file", str(CONFIG_FLAKE8_MYPY),
             "--python-executable", project_python(), *mypy_pretty,
             *extra.get("mypy", []), *targets],
        ),
        (
            "Ruff",
            [py, "-m", "ruff", "check", "--color", mode,
             "--config", str(CONFIG_RUFF), ruff_format,
             *extra.get("ruff", []), *targets],
        ),
        (
            "Ruff - Docstrings",
            [py, "-m", "ruff", "check", "--color", mode, "--isolated",
             "--select", "D101,D102,D103", ruff_format, *targets],
        ),
    ]


def run_check(
    name: str, cmd: list[str], env: dict[str, str], style: Style
) -> bool:
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=env,
    )
    if proc.returncode == 0:
        print(
            f"{style.green}✓{style.reset} {style.bold}{name}{style.reset}"
            " OK"
        )
        return True
    print(f"{style.red}✗{style.reset} {style.bold}{name}{style.reset} failed")
    print(proc.stdout, end="")
    return False


def run_checks(targets: list[str], docstring: bool, pretty: bool) -> int:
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

    ok = True
    checks = build_checks(targets, color, pretty, extra)
    checks = checks[-1:] if docstring else checks[:-1]
    for name, cmd in checks:
        ok = run_check(name, cmd, env, style) and ok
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
    print(f"{style.green}✓{style.reset} Installed pre-commit hook at "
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
    print(f"{style.green}✓{style.reset} Removed pre-commit hook at "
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
            "  pyminette -pc\n"
            "  pyminette --pre-commit\n"
            "  pyminette -upc\n"
            "  pyminette --uninstall-pre-commit\n"
            "  pyminette -d .\n"
            "  pyminette --docstring .\n"
            "  pyminette -e\n"
            "  pyminette -el\n"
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
    if args.edit_config:
        return edit_config(user_config_path())
    if args.edit_local_config:
        return edit_config(project_config_path())

    return run_checks(args.targets or ["."], args.docstring, args.pretty)
