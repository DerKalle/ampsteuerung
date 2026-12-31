# Änderungen

## 3.8 (31.12.2026)
- „Alle Presets sichern“, Laden und Speichern an der CVR sind deutlich schneller: Das Programm wartet nur noch, bis die Endstufe wirklich fertig ist.
- Geht der Speicherbefehl im Netzwerk verloren, versucht es das Programm noch einmal, statt einen Fehler zu melden.
- „Wieder öffnen“ nach einem Neustart: klappt auch, wenn das Programm direkt nach „Alles stumm“ abstürzt.

## 3.7 (31.12.2026)
- „Alles stumm“: „Wieder öffnen“ funktioniert auch nach einem Neustart des Programms, bis zu 12 Stunden lang und nur mit demselben Preset.
- Ein angebotener Gruppen-EQ bleibt auch nach mehreren Neustarts angeboten.
- Handys im WLAN: Die laufende Anzeige braucht nur noch einen Bruchteil der Daten.

## 3.6 (30.12.2026)
- Gruppen-EQ nach einem Absturz: Hat die Endstufe inzwischen ein anderes Preset, bietet das Programm den EQ jetzt an, statt ihn zu vergessen.
- Auch ein EQ, der erst kurz vor dem Absturz geändert wurde, wird nach dem Neustart erkannt.

## 3.5 (nicht einzeln veröffentlicht, in 3.6 enthalten)
- Texte: „Ganz sichern“ heißt jetzt „Alle Presets sichern“. Aus „der Amp“ und „der IPD“ werden „die Endstufe“ und „die IPD“.

## 3.4 (nicht einzeln veröffentlicht, in 3.6 enthalten)
- Gruppen-EQ: Das Programm kennt ihn nach einem Neustart oder Absturz wieder. Bisher zeigte es ihn flach an, und ein neuer EQ kam noch einmal obendrauf.
- Öffnen direkt nach einem Auftrag: Statt „unbekannter Wert“ steht dort jetzt, dass die Werte noch gelesen werden.
- Rückfrage bei mehr als 6 dB: Bei einigen Low-Shelf-Arten der CVR stand die falsche Frequenz dabei.
- Android: Die App erlaubt unverschlüsselte Verbindungen nur noch zu sich selbst.
- Hinweis für Mac, wie beim Aktualisieren die eigenen Daten erhalten bleiben.

## 3.3 (30.12.2026)
**Wichtig für die Sicherheit, bitte aktualisieren.**
- „Alles stumm“ und Gruppen-Mute gelten jetzt auch, während das Setup gerade überträgt, lädt, speichert oder einschaltet und während eine IPD in den Standby geht. Bisher konnte die Endstufe danach wieder aufgehen.
- Speichern auf einen Platz: Geht dabei etwas schief, sind die Ausgänge danach stumm statt offen.
- Gruppen-EQ: Wer schnell das Band wechselt und „+“ oder „−“ drückt, verstellt nicht mehr das neue Band mit dem Wert des alten.
- Setup, Live: „Rückgängig“ öffnet keine Ausgänge mehr, die inzwischen jemand stummgeschaltet hat.
- Gruppen: Beim Verteilen der Kanäle bleibt erhalten, was ein anderes Gerät inzwischen geändert hat.
- Umrechnen IPD → CVR: Eingangspegel und Aufholverstärkung zählen mit, vorher konnte die CVR viel zu laut oder zu leise sein.
- Gruppenpegel bleibt nicht mehr am untersten Anschlag hängen, und Presets über 0 dB fallen beim ersten Verstellen nicht mehr ab.
- Setup: Verknüpfte Kanäle bekommen Trim, Pegel und Mute nur noch gemeinsam, wenn sie vorher gleich waren.
- EQ-Punkte springen beim Anfassen nicht mehr, auch nicht bei mehr als 18 dB.
- „Unterschiede zeigen“ zählt Mutes nur mit, wenn sie sich wirklich ändern.
- Kurze WLAN-Aussetzer brechen die Anzeige eines laufenden Auftrags nicht mehr ab.
- Falsches Passwort: Warten muss nur das Gerät, das sich vertippt hat. Fremde Webseiten können das Programm nicht mehr über Umwege ansprechen.
- Linux: Das Update verlangt, dass das Programm vorher beendet ist.
- Kleinere Fehler in Anzeige, Verlauf und EQ-Kurve der IPD behoben. Danke an REVIEW für die gründliche Prüfung.

## 3.2 (29.12.2026)
- Programmcode komplett neu geordnet: kleine Module, englische Namen und Kommentare. Aussehen und Bedienung bleiben gleich, Gruppen, Einstellungen und Presets gelten weiter.
- Live im Setup: Änderungen mit Pfeiltasten und Mausrad gehen sofort in die Endstufe, vorher erst mit der nächsten anderen Änderung.
- CVR: Preset laden geht etwas schneller, der Stand wird vorher nur noch einmal statt viermal gelesen.
- Linux: Beim Aktualisieren verschwinden Dateien älterer Versionen, die es nicht mehr gibt.

## 3.1 (29.12.2026)
- CVR bleibt nach einem verlorenen Paket (z. B. im WLAN) nicht mehr bis zum Neustart des Programms stumm. Gefunden und behoben von [krichenbauer](https://github.com/krichenbauer) ([#1](https://github.com/DerKalle/ampsteuerung/pull/1)).
- Nix: Entwicklungsumgebung (`nix develop`), Demo mit simulierten Amps (`nix run .#demo`) und Hinweis auf gesperrte Firewall-Ports, ebenfalls von krichenbauer.
- Lange Presetnamen brechen im Fenster „Preset laden“ um.

## 3.0 (29.12.2026)
- Oberfläche aufgeräumt: Am Handy zeigt die Übersicht nur an, verstellt wird im eigenen Feld einer Gruppe. Schieber nur am Griff. Handy und Tablet sperren nach 2 Minuten.
- „Alles stumm“ steht unter „Programm“. Im Setup höchstens ein Fenster je Aktion.
- Flake für Nix und NixOS, Datenordner wählbar (`AMPSTEUERUNG_DATEN`).

## Mitmachen
Fehler und Vorschläge gern als Issue oder Pull-Request. Jeder Beitrag wird gelesen und getestet; was die Verbindung zu den Amps betrifft, vor der Veröffentlichung auch an einer echten Endstufe. Beiträge stehen unter derselben Lizenz wie das Projekt (AGPL-3.0 oder neuer).
