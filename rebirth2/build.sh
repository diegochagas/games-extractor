#!/usr/bin/env bash
# Saint Seiya Rebirth 2: refresh from the resource CDN and rebuild the tables, the gallery, the
# picture library and the story book. Re-runnable: every step skips what is already done, so a game
# update only costs the changed bundles, their pictures and the new lines of text.
#
#   build.sh                 full pass: CDN sync, tables, dump, gallery, art, story book
#   build.sh --cdn           only fetch what changed on the CDN and rebuild the tables
#   build.sh --story-only    only the story book (translation of the missing lines + .odt)
#
# env:
#   REBIRTH2_OUT    dump folder (default ~/Downloads/Saint Seiya Rebirth 2): client/, cdn/, dump/, Personagens/, Imagens/, Documentos/
#   REBIRTH2_APK    the APK, optional: bundles it holds are copied from it instead of downloaded
#                   (default: the .apk under $REBIRTH2_OUT/client, when there is one)
#   REBIRTH2_VENV   python with UnityPy (default ~/.cache/rebirth-venv, shared with unity/build.sh; created with pip if missing)
#   REBIRTH2_DUMP   bundle folders dump.py turns into files (default "textures/ ui/ audio/ languageres/")
#   REBIRTH2_ART    where art.py files the 2D art (default $REBIRTH2_OUT/Imagens)
#   REBIRTH2_WORK   work folder with node_modules (docx@8) (default ~/.cache/rebirth2-story)
#   DOCX_ODT        image-skills docx-odt-convert script (default: an image-skills checkout next to this repo)
#   AI_SERVER_URL   base URL of the AI server's OpenAI-compatible API (required for translation, no default)
#   LLM_MODEL       translation model on the AI server (default muse-glimmer-1.5-30b-low)
set -euo pipefail
MODE="${1:-}"
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="${REBIRTH2_OUT:-$HOME/Downloads/Saint Seiya Rebirth 2}"
VENV="${REBIRTH2_VENV:-$HOME/.cache/rebirth-venv}"
W="${REBIRTH2_WORK:-$HOME/.cache/rebirth2-story}"
DOCX_ODT="${DOCX_ODT:-$(dirname "$(dirname "$HERE")")/image-skills/docx-odt-convert/scripts/convert.py}"
DUMP="$OUT/dump"
step() { printf '\n== %s\n' "$1"; }

[ -x "$VENV/bin/python" ] || { step "venv with UnityPy -> $VENV"; python3 -m venv "$VENV"; "$VENV/bin/pip" install -q UnityPy; }
PY="$VENV/bin/python"

if [ "$MODE" != "--story-only" ]; then
  APK="${REBIRTH2_APK:-$(find "$OUT/client" -maxdepth 1 -name '*.apk' 2>/dev/null | head -1 || true)}"
  SEED=(); [ -f "$APK" ] && SEED=(--seed "$APK")
  step "CDN: every bundle that changed"
  python3 "$HERE/cdn.py" sync "$OUT/cdn" "${SEED[@]}" --workers 32
  step "game tables"
  "$PY" "$HERE/tables.py" scripts "$OUT/cdn/luascript/luascript_bundle.assetbundle" "$DUMP/lua"
  python3 "$HERE/tables.py" convert "$DUMP/lua" "$DUMP/tables"
  [ "$MODE" = "--cdn" ] && { echo "done (CDN only)"; exit 0; }
  step "dump: pictures, text and audio of the changed bundles"
  ONLY=(); for prefix in ${REBIRTH2_DUMP:-textures/ ui/ audio/ languageres/}; do ONLY+=(--only "$prefix"); done
  "$PY" "$HERE/dump.py" "$OUT/cdn" "$DUMP/assets" "${ONLY[@]}" --workers 6
  step "gallery -> $OUT/Personagens"
  rm -rf "$OUT/Personagens"; python3 "$HERE/roles.py" "$DUMP" "$OUT/Personagens"
  ART="${REBIRTH2_ART:-$OUT/Imagens}"
  step "2D art library -> $ART (only new pictures)"
  python3 "$HERE/art.py" "$DUMP" "$ART"
fi

step "story dump"
python3 "$HERE/story/story_dump.py" "$DUMP"
step "translation of the lines not cached yet (AI server, ${LLM_MODEL:-muse-glimmer-1.5-30b-low})"
python3 "$HERE/story/translate_ptbr.py" run "$DUMP" --batch 30
python3 "$HERE/story/translate_ptbr.py" check "$DUMP" || echo "-- some strings are still untranslated: they appear in Chinese in the book"
[ -f "$DOCX_ODT" ] || { echo "docx-odt-convert not found: set DOCX_ODT"; exit 2; }
mkdir -p "$W"; [ -d "$W/node_modules/docx" ] || (cd "$W" && npm install --silent docx@8)
step "story book"
python3 "$HERE/story/story_prep.py" "$DUMP" "$W"
rm -rf "$W/docx"; mkdir -p "$W/docx"; NODE_PATH="$W/node_modules" node "$HERE/story/build.js" "$W/story_book.json" "$W/docx"
step "odt -> $OUT/Documentos"
python3 "$DOCX_ODT" "$W/docx" --to odt --output "$OUT/Documentos" --overwrite
echo "done: $OUT"
