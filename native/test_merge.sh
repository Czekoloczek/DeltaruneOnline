#!/bin/sh
# Runs native/build/test_merge.exe (see test_merge.c): no hit and no press of the FIGHT bar may get lost while the
# delay changes. On Linux under Wine (WINE=path picks another one), on Windows (Git Bash) natively.
# Needs sh native/build.sh first.
set -eu
cd "$(dirname "$0")/build"
[ -f test_merge.exe ] || { echo "build first: sh native/build.sh"; exit 2; }
case "$(uname -s)" in
    MINGW*|MSYS*|CYGWIN*) exec ./test_merge.exe ;;
esac
export WINEDEBUG=-all WINEDLLOVERRIDES="mscoree,mshtml="
export WINEPREFIX="${WINEPREFIX:-${XDG_CACHE_HOME:-$HOME/.cache}/dronline-test/pair}"
unset TMPDIR                                    # the Wine 9.0 of Ubuntu 24.04 aborts at start when it is set
mkdir -p "$(dirname "$WINEPREFIX")"
exec "${WINE:-wine}" test_merge.exe
