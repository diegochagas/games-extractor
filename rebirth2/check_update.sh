#!/usr/bin/env bash
# Did the Saint Seiya Rebirth 2 CDN publish anything new (new characters, story, pictures)?
# Prints the CDN tag and "UPDATED" (exit 0) when the CDN lists bundles that $REBIRTH2_OUT/cdn does not
# hold with the same MD5, "NO CHANGE" (exit 1) otherwise. Downloads only the file list (5 MB), never
# a bundle, and changes nothing on disk: run build.sh afterwards, which makes the next check say
# NO CHANGE. Exit 2 = no dump yet, or the CDN could not be reached.
# usage: check_update.sh        env: REBIRTH2_OUT (default ~/Downloads/Saint Seiya Rebirth 2)
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="${REBIRTH2_OUT:-$HOME/Downloads/Saint Seiya Rebirth 2}"
[ -f "$OUT/cdn/.synced.json" ] || { echo "no dump in $OUT (run build.sh once first)"; exit 2; }
python3 "$HERE/cdn.py" status "$OUT/cdn"
case $? in
  0) echo "UPDATED: the CDN has bundles this dump does not"; exit 0 ;;
  1) echo "NO CHANGE"; exit 1 ;;
  *) echo "check failed: the CDN did not answer as expected"; exit 2 ;;
esac
