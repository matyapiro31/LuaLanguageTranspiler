#!/bin/sh
# Thin wrapper: all logic lives in regress.py (portable). Works from sh/bash/zsh.
dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if command -v python3 >/dev/null 2>&1; then
  exec python3 "$dir/regress.py" "$@"
else
  exec python "$dir/regress.py" "$@"
fi
