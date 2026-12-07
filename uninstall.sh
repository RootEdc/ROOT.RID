#!/bin/sh
set -eu
ROOT_RID_SOURCE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec python3 "$ROOT_RID_SOURCE/scripts/install.py" uninstall "$@"
