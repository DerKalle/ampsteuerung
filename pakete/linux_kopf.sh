#!/bin/sh
# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
#
# Ampsteuerung __VERSION__ für Linux
#   Installieren:  sh Ampsteuerung_Linux.sh
#   Entfernen:     sh Ampsteuerung_Linux.sh weg
#
# Set AMP_NICHT_STARTEN=1 to install without starting.

DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
FOLDER="$DATA/ampsteuerung"
MENU_ENTRY="$DATA/applications/ampsteuerung.desktop"
COMMAND="$HOME/.local/bin/ampsteuerung"

fail() {
  echo "$1"
  exit 1
}

remove_program() { # Data and presets of the user stay
  rm -f "$FOLDER"/programm/*.py "$FOLDER"/programm/*.html
  rm -rf "$FOLDER/programm/ui" "$FOLDER/programm/ampcontrol" "$FOLDER/programm/__pycache__"
}

if [ "$1" = weg ]; then
  rm -f "$MENU_ENTRY" "$COMMAND"
  remove_program
  echo "Entfernt. Eigene Presets und Aufzeichnungen liegen noch in $FOLDER"
  exit 0
fi

python3 -I -c 'import sys; sys.exit(sys.version_info < (3, 8))' 2> /dev/null ||
  fail "Python 3.8 oder neuer fehlt. Bitte über die Paketverwaltung installieren (python3)."

# -I: never load a json.py that lies next to this file in the download folder
is_running() {
  python3 -I - << 'END' 2> /dev/null
import json, urllib.request
answer = urllib.request.urlopen("http://127.0.0.1:8770/wer", timeout=2)
assert json.load(answer)["programm"] == "Ampsteuerung"
END
}

# Otherwise the new pages would talk to the old program
is_running && fail "Ampsteuerung läuft noch. Bitte erst beenden (Seite „Programm“)."

mkdir -p "$FOLDER" "$(dirname "$MENU_ENTRY")" "$(dirname "$COMMAND")" || exit 1
remove_program # Parts of older versions that do not exist any more
tail -n +__FIRST_LINE__ "$0" | tar xz -C "$FOLDER" ||
  fail "Datei beschädigt, bitte neu herunterladen."

cat > "$COMMAND" << END
#!/bin/sh
cd "$FOLDER/programm" && exec python3 ampsteuerung.py "\$@"
END
chmod +x "$COMMAND"

cat > "$MENU_ENTRY" << END
[Desktop Entry]
Type=Application
Name=Ampsteuerung
Comment=CVR DSP-3004 und LAB.gruppen IPD2400
Exec="$COMMAND"
Icon=$FOLDER/amp.png
Terminal=false
Categories=AudioVideo;Audio;
END

echo "Installiert. Start über das Anwendungsmenü (Ampsteuerung) oder: $COMMAND"
if [ -z "$AMP_NICHT_STARTEN" ]; then
  nohup "$COMMAND" > /dev/null 2>&1 &
fi
exit 0
