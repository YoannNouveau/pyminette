# pyminette

<div align="center">

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![Flake8](https://img.shields.io/badge/linting-Flake8-blue)](https://flake8.pycqa.org/)
[![Mypy](https://img.shields.io/badge/typing-Mypy-blue)](https://mypy.readthedocs.io/)
[![Ruff](https://img.shields.io/badge/linting-Ruff-blue)](https://docs.astral.sh/ruff/)
  <br/>
[![42 BKK](https://img.shields.io/badge/42-BKK-36BBBC)](https://www.42bangkok.com/)
![Demonic Tech](https://img.shields.io/badge/Demonic%20Sect-Forbidden%20Tech-crimson)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

  <p>
    <strong>
      Because I know you've been secretly missing Norminette.
    </strong>
  </p>
  <p>
    Pyminette: One command. Three tools. 42-style Python checks.
  </p>
</div>

---

`pyminette` is a lightweight command-line tool that combines Flake8, Mypy and Ruff with a configuration designed around the Python coding standards of the 42 curriculum.

It provides a consistent way to check code style, type annotations and class member access without having to configure and invoke each tool individually.

## Features

- **Flake8:** Enforces code style and formatting conventions.
- **Mypy:** Checks type annotations and Python 3.10 compatibility.
- **Ruff:** Detects access to private class members.
- **Docstrings:** Optional checks for public classes, methods and functions.
- **Pretty output:** Switch between concise and detailed diagnostic output.
- **Custom rules:** Extend the default configuration with additional arguments for each tool.
- **Global configuration:** Define personal rules that apply across projects.
- **Local configuration:** Override or extend rules for individual projects.
- **Virtual environments:** Automatically detects the active virtual environment for Mypy's dependency resolution.
- **Pre-commit:** Automatically runs checks before Git commits.

## Table of Contents

- [Requirements](#requirements)
- [Installation](#installation)
    - [With pipx (recommended)](#with-pipx-recommended)
    - [From source](#from-source)
- [Usage](#usage)
    - [Pretty output](#pretty-output)
    - [Verbose output](#verbose-output)
    - [Docstring checks](#docstring-checks)
    - [Custom configuration](#custom-configuration)
    - [Cache](#cache)
    - [Pre-commit hook](#pre-commit-hook)
- [Configuration](#configuration)
    - [Global configuration](#global-configuration)
    - [Local configuration](#local-configuration)
    - [Mypy virtual environment](#mypy-virtual-environment)
- [Rules](#rules)
    - [Flake8](#flake8)
    - [Mypy](#mypy)
    - [Ruff](#ruff)
- [Uninstall](#uninstall)
- [Contributing](#contributing)
- [License](#license)

## Requirements

- Python 3.10+
- Git (only required for the pre-commit hook)

## Installation

### With pipx (recommended)

From a 42 Cluster, install `pipx` first.

Via user-level installation with pip:

```sh
python3 -m pip install --user pipx
python3 -m pipx ensurepath
```

Once pipx is installed:

```sh
pipx install pyminette
```

On Debian/Ubuntu systems where you have permission to install system packages:

```sh
sudo apt update
sudo apt install pipx
pipx ensurepath

pipx install pyminette
```

This installs pyminette and its dependencies in an isolated environment.

### From source

```sh
git clone https://github.com/YoannNouveau/pyminette.git
cd pyminette
pipx install .
```

This installs pyminette from the local source directory.

Make sure `~/.local/bin` is included in your `PATH`.

## Usage

Run pyminette without arguments to check the current directory:

```sh
pyminette
```

You can also specify directories, files or shell-expanded patterns:

```sh
pyminette                      # Check the current directory
pyminette src/                 # Check a directory
pyminette file_a.py ex*/*.py   # Check specific files
```

pyminette runs Flake8, Mypy and Ruff with its bundled rules. If there are no Python files to check (after exclusions such as hidden directories and `__pycache__`), it says so and exits successfully without running any tool.

**Exit codes:**

- `0`: every check passed, or there was nothing to check.
- `1`: at least one check failed.
- `2`: a custom configuration file is invalid.

Colors are automatically enabled when output is sent to a terminal and disabled when output is piped or when the `NO_COLOR` environment variable is set.

### Pretty output

By default, pyminette uses concise diagnostic output.

Use `-p` or `--pretty` to enable more detailed output:

```sh
pyminette -p
pyminette --pretty src/
```

Pretty mode enables:

- **Flake8:** Displays the relevant source code with `--show-source`.
- **Mypy:** Uses `--pretty` for formatted diagnostics.
- **Ruff:** Uses its `full` output format, showing the source around each error.

### Verbose output

Use `-v` or `--verbose` to list every checked file under each check, with its result:

```sh
pyminette -v
pyminette --verbose src/
```

```
✓ Flake8 OK
    ✓ main.py
    ✓ utils/helpers.py
✗ Mypy failed
    ✓ main.py
    ✗ utils/helpers.py
utils/helpers.py:12: error: Missing return statement  [return]
```

Options can be combined, for example `pyminette -vp`.

### Docstring checks

Docstring checks are optional and can be enabled with `-d` or `--docstring`.

```sh
pyminette -d
pyminette -d .
pyminette --docstring src/
```

This checks that public classes, methods and functions have docstrings, using Ruff's `D101`, `D102` and `D103` rules.

In this mode, only the docstring check runs, and custom configuration is ignored.

### Custom configuration

pyminette supports additional rules for each tool through custom configuration files.

There are two configuration scopes:

- **Global:** Personal rules applied across projects, stored in `~/.config/pyminette/custom_config.toml` (or under `$XDG_CONFIG_HOME` if set).
- **Local:** Project-specific rules stored in a `.pyminette.toml` file. pyminette uses the nearest one between the current directory and the repository root, and creates new ones at the repository root.

Both apply; when they conflict, the local configuration takes precedence.

Use the following options to edit them:

```sh
pyminette -e       # Edit global configuration
pyminette -el      # Edit local configuration
```

Both commands open the configuration in the editor specified by `$VISUAL` or `$EDITOR`, falling back to `nano` or `vi`. The file is validated when the editor closes.

When a configuration file does not exist yet, pyminette creates it from a template:

```toml
# Custom pyminette rules: extra command-line arguments for each tool.
# Uncomment the lines you want.

[flake8]
# args = ["--max-complexity=10"]

[mypy]
# args = ["--disallow-any-explicit"]

[ruff]
# args = ["--extend-select=B"]
```

Each section accepts additional command-line arguments for its respective tool.

For example, to enable additional Ruff rules:

```toml
[ruff]
args = ["--extend-select=B"]
```

Custom arguments extend the bundled pyminette rules rather than replacing them, so you don't have to maintain a separate configuration for each tool. Repeated Flake8 `--extend-select` and `--extend-ignore` options from both scopes are merged.

### Cache

Mypy and Ruff keep their caches in a single `.pyminette_cache/` directory at the project root (the Git repository root, or the current directory outside a repository), instead of creating `.mypy_cache/` and `.ruff_cache/`.

Remove the cache:

```sh
pyminette -c
# or
pyminette --clean
```

Add the cache directory to the repository's `.gitignore`:

```sh
pyminette -gi
# or
pyminette --gitignore
```

Remove it from `.gitignore`:

```sh
pyminette -ugi
# or
pyminette --uninstall-gitignore
```

`-gi` is idempotent: it does nothing if the entry is already present, in any common form. `-ugi` leaves other lines untouched and deletes the `.gitignore` if the cache entry was the only thing in it.

### Pre-commit hook

pyminette can install a Git pre-commit hook to automatically run its checks before each commit.

Install the hook:

```sh
pyminette -pc
# or
pyminette --pre-commit
```

Remove the hook:

```sh
pyminette -upc
# or
pyminette --uninstall-pre-commit
```

The hook blocks commits when checks fail. If pyminette can no longer be found (for example after a virtual environment was rebuilt), the hook lets the commit through instead of blocking it.

Safety measures:

- `-pc` refuses to overwrite an existing pre-commit hook that wasn't created by pyminette.
- `-upc` only removes the hook if it was created by pyminette.
## Configuration

pyminette ships with its default configuration files alongside the package.

| File | Purpose |
|---|---|
| `config/pyminette.cfg` | Flake8 and Mypy configuration |
| `config/pyminette_ruff.toml` | Ruff configuration |

These files define the baseline rules used by pyminette.

Custom configuration files allow users to extend this baseline without modifying the package itself.

### Global configuration

The global configuration is stored in:

```text
$XDG_CONFIG_HOME/pyminette/custom_config.toml
```

If `XDG_CONFIG_HOME` is not defined, pyminette uses:

```text
~/.config/pyminette/custom_config.toml
```

Global rules apply across projects.

Edit this configuration with:

```sh
pyminette -e
```

### Local configuration

Local configuration is stored at the project's root:

```text
.pyminette.toml
```

It allows project-specific rules without changing your global configuration.

Edit it with:

```sh
pyminette -el
```

Local and global configurations provide additional command-line arguments for Flake8, Mypy and Ruff.

### Mypy virtual environment

When running Mypy, pyminette automatically detects the active virtual environment through the `VIRTUAL_ENV` environment variable.

If an active virtual environment is found, its Python executable is passed to Mypy through `--python-executable`.

This allows Mypy to discover installed packages and their type information from the project's environment, rather than relying on the isolated environment in which pyminette itself is installed.

If no active virtual environment is detected, pyminette falls back to `python3` from `PATH`, or the interpreter running pyminette if `python3` is unavailable.

## Rules

The default configuration is designed around the Python requirements and coding conventions of the 42 curriculum.

The following sections explain the selected rules and the reasoning behind them.

### Flake8

The 42 curriculum requires code to respect Flake8 linting standards.

The following configuration establishes the baseline:

| Option | Value | Purpose |
|---|---:|---|
| `max-line-length` | `79` | Limits lines to 79 characters. |
| `indent-size` | `4` | Enforces four-space indentation. |
| `max-complexity` | `10` | Limits cyclomatic complexity. |

`max-line-length` and `indent-size` establish the basic formatting conventions.

`max-complexity = 10` is not a strict 42 requirement, but is recommended as a reasonable default.

It uses McCabe's cyclomatic complexity metric to identify functions with excessive branching. Keeping complexity at or below 10 encourages simpler, more maintainable functions.

**Excluded paths**

The configuration excludes common directories and files that should not be linted:

- Hidden directories (`.venv`, `.git`, etc.).
- Hidden files.
- `__pycache__` directories.

References:

- [Flake8 configuration](https://flake8.pycqa.org/en/latest/user/configuration.html)
- [Flake8 command-line options](https://flake8.pycqa.org/en/latest/user/options.html)
- [McCabe complexity](https://flake8.pycqa.org/en/latest/user/options.html#cmdoption-flake8-max-complexity)

### Mypy

Mypy enforces type annotations and checks code against Python 3.10 compatibility.

The configuration enables strict mode:

```ini
python_version = 3.10
strict = true
```

`python_version = 3.10` tells Mypy to check code as compatible with Python 3.10. It does not determine which Python executable runs Mypy.

`strict = true` enables a collection of additional checks designed to catch common typing mistakes and encourage explicit type annotations.

The configuration also explicitly sets several important options:

| Option | Purpose |
|---|---|
| `check_untyped_defs` | Type-checks function bodies even when their signatures lack annotations. |
| `disallow_untyped_defs` | Requires complete type annotations on functions and methods. |
| `disallow_incomplete_defs` | Rejects partially annotated function signatures. |
| `no_implicit_optional` | Requires optional types to be explicitly declared. |
| `warn_return_any` | Warns when a function with a non-`Any` return annotation returns an `Any` value. |
| `warn_unused_ignores` | Detects unnecessary `# type: ignore` comments. |

Some of these options are already enabled by strict mode. They are listed explicitly to document the intended policy.

**Excluded paths**

The configuration excludes directories that should not be checked as project source:

- `site-packages`: Installed third-party Python packages.
- `node_modules`: Node.js dependencies.
- `__pycache__`: Python bytecode cache.
- Hidden files and directories.

References:

- [Mypy strict mode](https://mypy.readthedocs.io/en/stable/command_line.html#cmdoption-mypy-strict)
- [Mypy configuration file](https://mypy.readthedocs.io/en/stable/config_file.html)
- [Mypy command-line options](https://mypy.readthedocs.io/en/stable/command_line.html)

### Ruff

Ruff is used for two purposes:

1. Detecting access to private class members.
2. Optionally checking docstrings.

**SLF001 — Private member access**

`SLF001` detects access to private members of a class from outside that class.

In Python, members prefixed with a single underscore are conventionally considered private and intended for internal use.

Accessing these members from outside their class can create unintended dependencies on implementation details that may change without notice.

This check helps encourage encapsulation and the use of public interfaces.

This rule is mandatory in the default configuration.

**Docstring checks (optional)**

The following rules are enabled when running pyminette with `-d` or `--docstring`:

| Rule | Description |
|---|---|
| `D101` | Missing docstring in a public class. |
| `D102` | Missing docstring in a public method. |
| `D103` | Missing docstring in a public function. |

These checks are optional because docstring requirements may vary between projects.

References:

- [Ruff — SLF001: Private member accessed](https://docs.astral.sh/ruff/rules/private-member-access/)
- [Ruff — D101: Missing docstring in public class](https://docs.astral.sh/ruff/rules/undocumented-public-class/)
- [Ruff — D102: Missing docstring in public method](https://docs.astral.sh/ruff/rules/undocumented-public-method/)
- [Ruff — D103: Missing docstring in public function](https://docs.astral.sh/ruff/rules/undocumented-public-function/)

## Uninstall

If installed through pipx:

```sh
pipx uninstall pyminette
```

If installed from source:

```sh
./uninstall.sh
```

Pre-commit hooks are installed separately in each Git repository. Remove them with `pyminette -upc` before uninstalling pyminette.

## Contributing

Contributions, bug reports and suggestions are welcome!

See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup and contribution guidelines.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
