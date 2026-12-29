#!/bin/bash
# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
# Starts the program on macOS and helps if Python is missing.
cd "$(dirname "$0")/programm" || exit 1

DOWNLOAD_PAGE=https://www.python.org/downloads/macos/
PLACES=(
  /Library/Frameworks/Python.framework/Versions/Current/bin/python3
  /opt/homebrew/bin/python3
  /usr/local/bin/python3
)

find_python() {
  for place in "${PLACES[@]}"; do
    if [ -x "$place" ] &&
      "$place" -c 'import sys; sys.exit(sys.version_info < (3, 8))' 2> /dev/null; then
      echo "$place"
      return
    fi
  done
  # Without the developer tools this one only opens an installer, so ask for them first
  if xcode-select -p > /dev/null 2>&1; then
    echo /usr/bin/python3
  fi
}

PYTHON=$(find_python)
if [ -z "$PYTHON" ]; then
  TEXT="Es fehlt Python (kostenlos). Ich öffne die Downloadseite: "
  TEXT+="bitte installieren und danach Ampsteuerung noch einmal starten."
  osascript -e "display dialog \"$TEXT\" buttons {\"OK\"} default button 1" > /dev/null 2>&1
  open "$DOWNLOAD_PAGE"
  exit 1
fi

nohup "$PYTHON" ampsteuerung.py > /dev/null 2>&1 &
echo "Ampsteuerung startet, der Browser öffnet sich gleich. Dieses Fenster kannst du schließen."
