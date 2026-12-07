#!/usr/bin/env bash
set -euo pipefail

root=$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)
bin_dir="${PREFIX:-$HOME/.local}/bin"

mkdir -p "$bin_dir"
chmod +x "$root/bin/pyminette"
ln -sf "$root/bin/pyminette" "$bin_dir/pyminette"
echo "✓ Linked $bin_dir/pyminette -> $root/bin/pyminette"

case ":$PATH:" in
    *":$bin_dir:"*) ;;
    *) echo "Note: $bin_dir is not in your PATH. Add this to your shell rc:"
       echo "    export PATH=\"$bin_dir:\$PATH\"" ;;
esac

for tool in flake8 mypy ruff; do
    command -v "$tool" >/dev/null || echo "Warning: $tool not found in PATH"
done
