"""Command-line interface for pyminette."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

CONFIG_DIR = Path(__file__).parent / "config"
CONFIG_FLAKE8_MYPY = CONFIG_DIR / "pyminette.cfg"
CONFIG_RUFF = CONFIG_DIR / "pyminette_ruff.toml"
HOOK_MARKER = "# pyminette-managed-hook"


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
# Checks
# --------------------------------------------------------------------------

def build_checks(
    targets: list[str], color: bool
) -> list[tuple[str, list[str]]]:
    mode = "always" if color else "never"
    py = sys.executable  # run tools from our own environment (pipx-safe)
    return [
        (
            "Flake8",
            [py, "-m", "flake8", "--color", mode,
             "--config", str(CONFIG_FLAKE8_MYPY), *targets],
        ),
        (
            "Mypy",
            [py, "-m", "mypy", "--config-file", str(CONFIG_FLAKE8_MYPY),
             "--python-executable", project_python(), *targets],
        ),
        (
            "Ruff",
            [py, "-m", "ruff", "check", "--color", mode,
             "--config", str(CONFIG_RUFF), *targets],
        ),
        (
            "Ruff - Docstrings",
            [py, "-m", "ruff", "check", "--color", mode, "--isolated",
             "--select", "D101,D102,D103", *targets],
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


def run_checks(targets: list[str], docstring: bool) -> int:
    color = color_enabled()
    style = Style(color)

    env = os.environ.copy()
    if color:
        env["MYPY_FORCE_COLOR"] = "1"  # mypy only reads this env var

    ok = True
    checks = build_checks(targets, color)
    checks = checks[-1:] if docstring else checks[:-1]
    for name, cmd in checks:
        ok = run_check(name, cmd, env, style) and ok
    return 0 if ok else 1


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
            "  pyminette -pc\n"
            "  pyminette --pre-commit\n"
            "  pyminette -upc\n"
            "  pyminette --uninstall-pre-commit\n"
            "  pyminette -d .\n"
            "  pyminette --docstring .\n"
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
    parser.add_argument(
        "-d", "--docstring", action="store_true",
        help="only check for dosctrings in class and functions"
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

    return run_checks(args.targets or ["."], args.docstring)
