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

## Lizenz

© 2026 Tobias McFadden, [AGPL-3.0](LICENSE) oder neuer, ohne jede Gewährleistung. Kein Produkt der Gerätehersteller. Konzept und Tests von Tobias McFadden, Code und Texte größtenteils von Claude (Anthropic).
