#!/bin/bash
# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
#
# Builds the packages: bash pakete/packen.sh
#
# Linux and Mac need only bash, tar and zip. Whatever is missing for the others is left out.
#   OUTPUT_FOLDER    target, default: ausgabe/
#   WINDOWS_PYTHON   folder with the "embeddable" Python of python.org, also needs makensis
#   ANDROID_HOME     Android SDK, also needs gradle or GRADLE=path
#   AMP_KEY_FOLDER   folder with schluessel.jks and schluessel.txt, otherwise signed for tests only
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
PACKAGING=$ROOT/pakete
PROGRAM=$ROOT/programm
OUTPUT=${OUTPUT_FOLDER:-$ROOT/ausgabe}
VERSION=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' "$PROGRAM/ampsteuerung.py")
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

copy_program() { # target
  mkdir -p "$1"
  cp "$PROGRAM"/*.py "$PROGRAM"/*.html "$1"
  cp -r "$PROGRAM/ui" "$PROGRAM/ampcontrol" "$1"
  find "$1" -name __pycache__ -prune -exec rm -rf {} +
}

prepare() { # folder: program, instructions and license
  copy_program "$1/programm"
  cp "$ROOT/LIESMICH.txt" "$1"
  cp "$ROOT/LICENSE" "$1/LIZENZ.txt"
}

build_linux() {
  local folder=$WORK/linux target=$OUTPUT/Ampsteuerung_Linux.sh
  prepare "$folder"
  cp "$PACKAGING/amp.png" "$folder"
  # A script with an archive behind its last line
  local first_line=$(($(wc -l < "$PACKAGING/linux_kopf.sh") + 1))
  sed "s/__VERSION__/$VERSION/; s/__FIRST_LINE__/$first_line/" \
    "$PACKAGING/linux_kopf.sh" > "$target"
  tar cz -C "$folder" --owner=0 --group=0 . >> "$target"
}

build_mac() {
  local folder=$WORK/mac/Ampsteuerung target=$OUTPUT/Ampsteuerung_Mac.zip
  prepare "$folder"
  cp "$PACKAGING/mac_start.command" "$folder/Ampsteuerung starten.command"
  chmod +x "$folder/Ampsteuerung starten.command"
  rm -f "$target"
  (cd "$WORK/mac" && zip -qry "$target" Ampsteuerung)
}

build_windows() {
  if [ -z "${WINDOWS_PYTHON:-}" ] || ! command -v makensis > /dev/null; then
    echo "Windows left out: makensis or WINDOWS_PYTHON is missing"
    return
  fi
  local folder=$WORK/windows
  prepare "$folder"
  cp -r "$WINDOWS_PYTHON" "$folder/python"
  find "$folder/python" -name __pycache__ -prune -exec rm -rf {} +
  cp "$PACKAGING/amp.ico" "$folder"
  makensis -V2 "-DVERSION=$VERSION" "-DCONTENT=$folder" \
    "-DOUTPUT=$OUTPUT/Ampsteuerung_Windows.exe" "$PACKAGING/windows.nsi"
}

build_android() {
  if [ -z "${ANDROID_HOME:-}" ]; then
    echo "Android left out: ANDROID_HOME is missing"
    return
  fi
  local folder=$WORK/android assets=$ROOT/android/app/src/main/assets
  copy_program "$folder"
  cp "$ROOT/LICENSE" "$folder/LIZENZ.txt"
  mkdir -p "$assets"
  rm -f "$assets/programm.zip"
  (cd "$folder" && zip -qr "$assets/programm.zip" .)
  (cd "$ROOT/android" && "${GRADLE:-gradle}" -q assembleRelease)
  cp "$ROOT/android/app/build/outputs/apk/release/app-release.apk" \
    "$OUTPUT/Ampsteuerung_Android.apk"
}

mkdir -p "$OUTPUT"
build_linux
build_mac
build_windows
build_android
ls -l "$OUTPUT"
