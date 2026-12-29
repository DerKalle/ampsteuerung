#!/bin/sh
# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
# Ampsteuerung __V__ fuer Linux. Aufruf:  sh Ampsteuerung_Linux.sh     Entfernen:  sh Ampsteuerung_Linux.sh weg
Z="${XDG_DATA_HOME:-$HOME/.local/share}/ampsteuerung"; M="${XDG_DATA_HOME:-$HOME/.local/share}/applications"; S="$HOME/.local/bin/ampsteuerung"
if [ "$1" = weg ]; then rm -f "$M/ampsteuerung.desktop" "$S"; rm -f "$Z"/programm/*.py "$Z"/programm/*.html; echo "Entfernt. Eigene Presets und Aufzeichnungen liegen noch in $Z"; exit 0; fi
python3 -c 'import sys; sys.exit(sys.version_info < (3, 8))' 2>/dev/null || { echo "Python 3.8 oder neuer fehlt. Bitte ueber die Paketverwaltung installieren (python3)."; exit 1; }
mkdir -p "$Z" "$M" "$HOME/.local/bin" || exit 1
tail -n +__N__ "$0" | tar xz -C "$Z" || { echo "Datei beschaedigt, bitte neu herunterladen."; exit 1; }
printf '#!/bin/sh\ncd "%s/programm" && exec python3 ampsteuerung.py "$@"\n' "$Z" > "$S"; chmod +x "$S"
printf '[Desktop Entry]\nType=Application\nName=Ampsteuerung\nComment=CVR DSP-3004 und LAB.gruppen IPD2400\nExec="%s"\nIcon=%s/amp.png\nTerminal=false\nCategories=AudioVideo;Audio;\n' "$S" "$Z" > "$M/ampsteuerung.desktop"
echo "Installiert. Start ueber das Anwendungsmenue (Ampsteuerung) oder: $S"
[ -n "$AMP_NICHT_STARTEN" ] || { nohup "$S" >/dev/null 2>&1 & }
exit 0
