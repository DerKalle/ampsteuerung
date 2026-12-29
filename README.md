# Ampsteuerung

Ein Programm für **CVR DSP-3004** und **LAB.gruppen IPD2400**: Übersicht, Gruppen mit gemeinsamem EQ, einzelne Amps und ein Preset-Editor. Es läuft lokal, die Oberfläche öffnet sich im Browser.

- [Online ausprobieren](https://mcfadden.de/tools/ampsteuerung/) (mit simulierten Amps)
- [Fertige Pakete](https://mcfadden.de/tools/ampsteuerung/download.html) für Windows, Mac, Linux und Android
- Bedienung in Kurzform: [LIESMICH.txt](LIESMICH.txt)

> **Achtung, Testfassung:** Das Programm ändert Pegel, Mute, Limiter und Presets an echten Endstufen. Falsche Werte können Lautsprecher zerstören. Erst ohne angeschlossene Boxen ausprobieren und vor dem Übertragen von Presets die Boxen abziehen.

## Direkt starten

Python ab 3.8 genügt, weitere Pakete braucht es nicht:

```sh
python3 programm/ampsteuerung.py
```

Danach http://localhost:8770 öffnen. Der Rechner muss im Netz der Amps sein. Die CVR-Software und IntelliDrive müssen geschlossen sein.

## Nix und NixOS

```sh
nix run github:DerKalle/ampsteuerung
```

Als Modul, damit auch die Firewall passt:

```nix
{
  inputs.ampsteuerung.url = "github:DerKalle/ampsteuerung";

  outputs = { nixpkgs, ampsteuerung, ... }: {
    nixosConfigurations.meinrechner = nixpkgs.lib.nixosSystem {
      system = "x86_64-linux";
      modules = [
        ./configuration.nix
        ampsteuerung.nixosModules.default
        {
          programs.ampsteuerung = {
            enable = true;
            openFirewall = true; # UDP 45454 und 50674, damit Amps von selbst gefunden werden
            # freigabe = true;   # TCP 8771 für Handy und Tablet
          };
        }
      ];
    };
  };
}
```

Presets und Aufzeichnungen liegen in `~/.local/share/ampsteuerung`. Mit `AMPSTEUERUNG_DATEN` lässt sich ein anderer Ordner wählen.

Ohne echte Amps ausprobieren: `nix run .#demo` startet zwei simulierte CVR und zwei IPD, die Oberfläche liegt dann auf http://localhost:8780.

Zum Entwickeln öffnet `nix develop` eine Shell mit Python und diesen Befehlen:

| Befehl | |
|---|---|
| `amp-start` | Programm direkt aus dem Checkout, Daten in `programm/daten` |
| `amp-demo` | wie `nix run .#demo`, aber mit dem Code aus dem Checkout |
| `amp-test [t_server …]` | Tests, ohne Angabe alle, die keinen Browser brauchen |
| `amp-pakete` | `pakete/packen.sh` |

`nix develop` und `nix run` öffnen keine Ports. Damit die Suche Amps findet, muss die Firewall UDP 45454 und 50674 durchlassen, z. B. über das Modul oben oder `networking.firewall.allowedUDPPorts = [ 45454 50674 ];`. Das sind eingehende Pakete: IPD melden sich ungefragt per Rundruf, CVR antworten auf einen Rundruf von ihrer eigenen Adresse. Amps mit fester Adresse (`--cvr IP`, `--ipd IP`) gehen auch ohne. Lässt die NixOS-Firewall die Ports nicht zu, zeigt `nix develop` beim Start einen Hinweis.

## Pakete selbst bauen

```sh
bash pakete/packen.sh
```

Das baut Linux und Mac sofort, Windows und Android mit den Werkzeugen, die oben im Skript stehen. `web/bauen.py` baut danach die Online-Ansicht und die Downloadseite.

## Aufbau

| Ordner | Inhalt |
|---|---|
| `programm` | das Programm, nur Python-Standardbibliothek |
| `pakete` | Installationspakete |
| `android` | App (Chaquopy) |
| `web` | Online-Ansicht und Downloadseite, fertig gebaut in `web/neu` |
| `test` | Tests mit simulierten Amps, z. B. `python3 test/t_server.py`. Tests der Oberfläche brauchen Playwright und Chrome. |

Unsere Boxenpresets sind nicht enthalten.

## Mitmachen

Fehler und Vorschläge gern als Issue oder Pull-Request, siehe [AENDERUNGEN.md](AENDERUNGEN.md).

## Lizenz

© 2026 Tobias McFadden, [AGPL-3.0](LICENSE) oder neuer, ohne jede Gewährleistung. Kein Produkt der Gerätehersteller. Konzept und Tests von Tobias McFadden, Code und Texte größtenteils von Claude (Anthropic).
