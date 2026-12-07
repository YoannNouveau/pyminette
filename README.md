```
$$$$$$$\                          $$\                      $$\     $$\               
$$  __$$\                         \__|                     $$ |    $$ |              
$$ |  $$ |$$\   $$\ $$$$$$\$$$$\  $$\ $$$$$$$\   $$$$$$\ $$$$$$\ $$$$$$\    $$$$$$\  
$$$$$$$  |$$ |  $$ |$$  _$$  _$$\ $$ |$$  __$$\ $$  __$$\\_$$  _|\_$$  _|  $$  __$$\ 
$$  ____/ $$ |  $$ |$$ / $$ / $$ |$$ |$$ |  $$ |$$$$$$$$ | $$ |    $$ |    $$$$$$$$ |
$$ |      $$ |  $$ |$$ | $$ | $$ |$$ |$$ |  $$ |$$   ____| $$ |$$\ $$ |$$\ $$   ____|
$$ |      \$$$$$$$ |$$ | $$ | $$ |$$ |$$ |  $$ |\$$$$$$$\  \$$$$  |\$$$$  |\$$$$$$$\ 
\__|       \____$$ |\__| \__| \__|\__|\__|  \__| \_______|  \____/  \____/  \_______|
          $$\   $$ |                                                                 
          \$$$$$$  |                                                                 
           \______/


An utilitary by <ynouveau@42bangkok.com>
```

# pyminette

A single command that runs Flake8, Mypy and Ruff with a 42-style configuration.

## Requirements

- Python 3.9+
- Git (only for the pre-commit hook)

## Installation

### With pipx (recommended)

```sh
pipx install pyminette
```

This installs flake8, mypy and ruff alongside it in an isolated environment.

### From source

```sh
git clone https://github.com/<you>/pyminette.git
cd pyminette
pipx install .
```

This symlinks `pyminette` into `~/.local/bin` (override with `PREFIX`).
Make sure `~/.local/bin` is in your `PATH`, and that `flake8` (>= 5.0),
`mypy` and `ruff` are installed.

## Usage

```sh
pyminette                      # check the current directory
pyminette src/                 # check a directory
pyminette file_a.py ex*/*.py   # check specific files
```

Exits non-zero if any check fails. Colors are enabled when output is a
terminal and disabled when piped or when `NO_COLOR` is set.

### Pre-commit hook

```sh
pyminette -pc     # install the hook in the current Git repo
pyminette -upc    # remove it
```

The hook blocks commits that fail the checks. `-pc` refuses to overwrite
a pre-commit hook it didn't create, and `-upc` only removes its own.

## Configuration

Config lives with the package:

| File | Used by |
|------|---------|
| `config/pyminette.cfg` | Flake8 and Mypy |
| `config/pyminette_ruff.toml` | Ruff |

Edit `config/pyminette_ruff.toml` to change the enabled Ruff rules,
e.g. add `"D"` to `select` to enable docstring checks.

## Uninstall

```sh
pipx uninstall pyminette      # if installed with pipx
./uninstall.sh                # if installed from source
```

Hooks are per-repo: run `pyminette -upc` in each repo first.

## License

<pick one: MIT is the usual choice>
