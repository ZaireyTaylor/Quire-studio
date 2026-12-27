#!/usr/bin/env bash
set -e
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
QUIRE_EDITION=public exec "$DIR/.venv/bin/python" "$DIR/main.py" "$@"
