# Änderungen

## 3.2 (29.12.2026)
- Programmcode komplett neu geordnet: kleine Module, englische Namen und Kommentare. Aussehen und Bedienung bleiben gleich, Gruppen, Einstellungen und Presets gelten weiter.
- Live im Setup: Änderungen mit Pfeiltasten und Mausrad gehen sofort in den Amp, vorher erst mit der nächsten anderen Änderung.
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
Fehler und Vorschläge gern als Issue oder Pull-Request. Jeder Beitrag wird gelesen und getestet; was die Verbindung zu den Amps betrifft, vor der Veröffentlichung auch an einem echten Amp. Beiträge stehen unter derselben Lizenz wie das Projekt (AGPL-3.0 oder neuer).
