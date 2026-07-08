#!/bin/sh
# Thin wrapper: all logic lives in build_all.py (portable). Works from sh/bash/zsh.
dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if command -v python3 >/dev/null 2>&1; then
  exec python3 "$dir/build_all.py" "$@"
else
  exec python "$dir/build_all.py" "$@"
fi
