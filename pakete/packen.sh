# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
# Baut die Pakete nach $AUS (Vorgabe: ausgabe/). Aufruf:  bash pakete/packen.sh
# Mac und Linux: nur bash, tar, zip. Windows zusaetzlich: makensis und WINPY=Ordner mit dem "embeddable" Python von python.org.
# Android zusaetzlich: ANDROID_HOME, GRADLE (Vorgabe gradle), AMP_SCHLUESSEL=Ordner mit schluessel.jks und schluessel.txt (ohne: Debug-Signatur).
# Was fehlt, wird mit Hinweis ausgelassen.
set -e
W=$(cd "$(dirname "$0")/.." && pwd); H=$W/pakete; Q=$W/programm; O=${AUS:-$W/ausgabe}
V=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' "$Q/ampsteuerung.py"); T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; mkdir -p "$O" "$T/w/programm" "$T/l/programm" "$T/m/Ampsteuerung/programm"
for z in "$T/w" "$T/l" "$T/m/Ampsteuerung"; do cp "$Q"/*.py "$Q"/*.html "$z/programm"; cp -r "$Q/ui" "$Q/ampcontrol" "$z/programm"; find "$z" -name __pycache__ -prune -exec rm -rf {} +; cp "$W/LIESMICH.txt" "$z"; cp "$W/LICENSE" "$z/LIZENZ.txt"; done
# Linux
cp "$H/amp.png" "$T/l"; N=$(($(wc -l < "$H/linux_kopf.sh")+1)); sed "s/__V__/$V/;s/__N__/$N/" "$H/linux_kopf.sh" > "$O/Ampsteuerung_Linux.sh"; tar cz -C "$T/l" --owner=0 --group=0 . >> "$O/Ampsteuerung_Linux.sh"
# Mac
cp "$H/mac_start.command" "$T/m/Ampsteuerung/Ampsteuerung starten.command"; chmod +x "$T/m/Ampsteuerung/Ampsteuerung starten.command"; rm -f "$O/Ampsteuerung_Mac.zip"; (cd "$T/m"; zip -qry "$O/Ampsteuerung_Mac.zip" Ampsteuerung)
# Windows
if [ -n "$WINPY" ] && command -v makensis >/dev/null; then
  cp -r "$WINPY" "$T/w/python"; cp "$H/amp.ico" "$T/w"; find "$T/w" -name __pycache__ -prune -exec rm -rf {} +
  makensis -V2 "-DV=$V" "-DINHALT=$T/w" "-DAUSGABE=$O/Ampsteuerung_Windows.exe" "$H/windows.nsi"
else echo "Windows ausgelassen: makensis oder WINPY fehlt"; fi
# Android
if [ -n "$ANDROID_HOME" ]; then
  mkdir -p "$W/android/app/src/main/assets"; rm -f "$W/android/app/src/main/assets/programm.zip"
  (cd "$T/l/programm"; cp "$W/LICENSE" LIZENZ.txt; zip -qr "$W/android/app/src/main/assets/programm.zip" *.py *.html ui ampcontrol LIZENZ.txt)
  (cd "$W/android"; "${GRADLE:-gradle}" -q assembleRelease); cp "$W/android/app/build/outputs/apk/release/app-release.apk" "$O/Ampsteuerung_Android.apk"
else echo "Android ausgelassen: ANDROID_HOME fehlt"; fi
ls -l "$O"
