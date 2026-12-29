#!/bin/bash
# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
# Ampsteuerung starten (macOS)
cd "$(dirname "$0")/programm" || exit 1
P=""
for x in /Library/Frameworks/Python.framework/Versions/Current/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3; do [ -x "$x" ] && "$x" -c 'import sys; sys.exit(sys.version_info < (3, 8))' 2>/dev/null && { P="$x"; break; }; done
[ -z "$P" ] && xcode-select -p >/dev/null 2>&1 && P=/usr/bin/python3
if [ -z "$P" ]; then
  osascript -e 'display dialog "Es fehlt Python (kostenlos). Ich öffne die Downloadseite: bitte installieren und danach Ampsteuerung noch einmal starten." buttons {"OK"} default button 1' >/dev/null 2>&1
  open https://www.python.org/downloads/macos/; exit 1
fi
nohup "$P" ampsteuerung.py >/dev/null 2>&1 &
echo "Ampsteuerung startet, der Browser öffnet sich gleich. Dieses Fenster kannst du schließen."
