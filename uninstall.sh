#!/usr/bin/env bash
set -euo pipefail

root=$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)
link="${PREFIX:-$HOME/.local}/bin/pyminette"

if [ -L "$link" ] && [ "$(readlink "$link")" = "$root/bin/pyminette" ]; then
    rm "$link"
    echo "✓ Removed $link"
else
    echo "Nothing to remove: $link is missing or doesn't point to this checkout"
fi

echo "Per-project hooks aren't removed automatically; run 'pyminette -upc' in each repo."
