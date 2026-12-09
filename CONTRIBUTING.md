# Contributing to pyminette

First of all, thanks for your interest in contributing to pyminette!

Whether it's reporting a bug, suggesting an improvement, fixing an issue or adding a feature, all contributions are welcome.

## Getting started

### 1. Fork and clone

Fork the repository on GitHub, then clone your fork:

```sh
git clone https://github.com/<your-username>/pyminette.git
cd pyminette
```

### 2. Set up your environment

Create and activate a virtual environment:

```sh
python3 -m venv .venv
source .venv/bin/activate
```

Install the project and its dependencies:

```sh
python3 -m pip install -e .
```

Make sure Flake8, Mypy and Ruff are available in your development environment.

## Making changes

A few guidelines help keep the project consistent:

- Keep the implementation simple and readable.
- Follow the existing coding conventions.
- Include type annotations for functions and methods.
- Avoid unnecessary dependencies.
- Preserve compatibility with Python 3.10+.
- Keep the tool's command-line interface consistent.
- Update the README when changing user-facing behavior.

### Code quality

Before submitting your changes, run pyminette against the project:

```sh
pyminette
```

You can also run the optional docstring checks:

```sh
pyminette -d
```

Make sure your changes pass the configured checks.

## Reporting issues

Found a bug or have an idea for an improvement?

Feel free to open a [GitHub issue](https://github.com/YoannNouveau/pyminette/issues).

When reporting a bug, please include:

- A description of the problem.
- Steps to reproduce it.
- Expected behavior.
- Actual behavior.
- Relevant error messages or output.

Feature suggestions are also welcome. Explain the use case and why you think the change would be useful.

## Pull requests

Pull requests are welcome!

Before submitting one:

1. Make sure your changes are focused and relevant.
2. Run the available checks.
3. Update documentation where necessary.
4. Explain what your changes do and why they are needed.

Keep pull requests reasonably small and focused whenever possible.

Thank you for helping improve pyminette!
