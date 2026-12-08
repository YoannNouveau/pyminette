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
git clone https://github.com/YoannNouveau/pyminette.git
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


### Checking for docstrings

```sh
# check only the docstrings for funcs and classes
pyminette -d 
pyminette -d .
pyminette --docstring src/
```

### Pre-commit hook

```sh
# Set up pre-commit hooks
pyminette -pc     # install the hook in the current Git repo
pyminette --pre-commit

# Unset pre-commit hooks
pyminette -upc    # remove it
pyminette --uninstall-pre-commit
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


## Rules


### Flake8

The 42 curriculum states that "Your code must respect the flake8 linter
standards", below are the basic flake8 standards set.

The only rule that is partially optional is `max-complexity = 10`. McCabe
complexity checking via Flake8's `max-complexity` option with a cutoff of 10 is
a common quality practice and Flake8's own doc uses it in its examples. Keeping
cyclomatic `complexity <= 10` encourages simpler functions.

1. `max-line-length = 79`: Set max line length to 79 characters.
2. `indent-size = 4`: Set indents to 4 spaces. 
3. `max-complexity = 10`: Not necessary, but highly recommended as a default complexit level

Excludes:
- `.*/`: All directory starting with a dot. `.venv`, `.git`, etc.
- `.*`: All files starting with a dot.
- `__pycache__`: All `__pycache__` files.


### Mypy

With mypy, we enforce that: "Your code must be written in Python 3.10+", and
that everything is typed correctly. The strict mode enforces explicit declarations. It adds about 7 more options like: `disallow_any_generics`, `disallow_untyped_calls`,
`disallow_untyped_decorators`, `disallow_subclassing_any`, `strict_equality`, `warn_redundant_casts`, `no_implicit_reexport` and `extra_checks`.

1. `python_version = 3.10`: All scripts must comply to python 3.10+.
2. `strict = true`: Mypy must be ran in strict mode.
3. `color_output = true`: For the blings.
4. `check_untyped_defs = true`: Tells Mypy to type-check the bodies of functions even if they lack annotations. Since 42 requires type hints, we still want Mypy to analyze code in all functions.
5. `disallow_untyped_defs = true`: Forbids any functiion or method signature
   missing type hints. This enforces 42's rule that all functions/methods must include type hints.
6. `disallow_incomplete_defs = true`: Even if some args are annotated, Mypy will error if others are not. Completes the previous rule.
7. `no_implicit_optional = true`: Forces explicit use of `Optional[...]`
8. `warn_return_any = true`: Warns if a function annotated with a non-`Any`. Helps catch unintended lack of type information. Part of the strict typing.
9. `warn_unused_ignores = true`: Warns about unused `# type: ignore` comments.
   This ensures that type ingores are meaningful. This is a quality check.

Excludes:
- `site-packages`: Default folder where python stores third-party libraries. (via pip for example)
- `node_modules`: Default folder where npm stores libraries.
- `__pycache__`: Bytecode caching for python
- `\..*`: dot files and dot folders.

### Ruff

Ruff is used to check if protected members of a class are accessed outside of
that class (mandatory), and it optionally checks with the `-d` or `--docstring`
flag for docstrings in public classes, public methods and functions.

1. `SLF`: (mandatory) Checks for the usage of a class' protected members from outside of the class.
2. `D101,D102,D103`: (optional) Checks for docstring in public classes (`D101`), in public methods (`D102`), and in functions (`D103`).

## License

MIT (see `LICENSE`)
