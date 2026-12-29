# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · AGPL-3.0-or-later
{
  description = "Ampsteuerung: Steuerung fuer CVR DSP-3004 und LAB.gruppen IPD2400";

  inputs.nixpkgs.url = "https://channels.nixos.org/nixos-26.11/nixexprs.tar.zst";

  outputs = { self, nixpkgs }:
    let
      lib = nixpkgs.lib;
      systems = [ "x86_64-linux" "aarch64-linux" "x86_64-darwin" "aarch64-darwin" ];
      forAll = f: lib.genAttrs systems (s: f nixpkgs.legacyPackages.${s});
      # The version is written in one place only: in the program itself
      version = builtins.head (builtins.match ".*\nVERSION = \"([0-9.]+)\".*"
        (builtins.readFile ./programm/ampsteuerung.py));

      # Ports of the simulators as in test/program.py: IPD, answers of the CVR, CVR
      simPorts = "54675,54454,54455";

      # Start scripts. `projectRoot` is a bash expression for the folder with programm/ and test/:
      # the checkout in the development shell (changes work at once), the store for `nix run`.
      scripts = pkgs: projectRoot: {
        start = pkgs.writeShellApplication {
          name = "amp-start";
          runtimeInputs = [ pkgs.python3 ];
          text = ''
            W=${projectRoot}
            exec python3 "$W/programm/ampsteuerung.py" "$@"
          '';
        };

        # Two simulated CVRs and two IPDs at 127.0.0.1-4, and the program at port 8780.
        # The data is in a temporary folder, so that real groups and presets stay untouched.
        demo = pkgs.writeShellApplication {
          name = "amp-demo";
          runtimeInputs = [ pkgs.python3 pkgs.coreutils ];
          text = ''
            W=${projectRoot}
            export PYTHONDONTWRITEBYTECODE=1 AMP_PROGRAMM="$W/programm"
            T=$(mktemp -d -t ampdemo.XXXXXX)
            export AMPSTEUERUNG_DATEN="''${AMPSTEUERUNG_DATEN:-$T}"
            python3 "$W/test/start_simulators.py" ${simPorts} > "$T/sim.log" 2>&1 &
            SIM=$!
            trap 'kill "$SIM" 2>/dev/null; rm -rf "$T"' EXIT
            sleep 1
            if ! kill -0 "$SIM" 2>/dev/null; then
              echo "Simulator startet nicht:" >&2; cat "$T/sim.log" >&2; exit 1
            fi
            echo "Demo mit simulierten Amps, Daten in $AMPSTEUERUNG_DATEN (wird beim Beenden geloescht)"
            python3 "$W/programm/ampsteuerung.py" --port 8780 --test ${simPorts} \
              --cvr 127.0.0.1 --cvr 127.0.0.2 --ipd 127.0.0.3 --ipd 127.0.0.4 "$@"
          '';
        };
      };

      help = ''
        echo
        echo "Ampsteuerung ${version} – Entwicklungsshell"
        echo
        echo "  amp-start [--netz] [--cvr IP] [--ipd IP]   Programm aus dem Checkout, http://localhost:8770"
        echo "  amp-demo                                   mit simulierten Amps, http://localhost:8780"
        echo "  amp-test [t_server ...]                    Tests (Vorgabe: alle ohne Browser)"
        echo "  amp-pakete                                 Installationspakete nach ausgabe/"
        echo
        echo "  Daten von amp-start liegen in programm/daten, anderer Ordner mit AMPSTEUERUNG_DATEN=..."
        echo "  Ohne Shell: nix run .  bzw.  nix run .#demo"
        echo
      '';

      # The search needs incoming UDP: IPDs announce themselves at 50674, CVRs answer a broadcast
      # from their own address to 45454, which the firewall does not see as part of a connection.
      # On NixOS the rules are in the start script of the firewall (iptables) or its rule set
      # (nftables), both readable in the store. Rules added by hand are not visible without root.
      firewall = ''
        ( if [ -e /etc/NIXOS ] && command -v systemctl >/dev/null; then
          rule=""
          if systemctl is-active --quiet firewall; then
            service=firewall
            rule="sudo iptables -I nixos-fw -p udp --dport 45454 -j nixos-fw-accept
            sudo iptables -I nixos-fw -p udp --dport 50674 -j nixos-fw-accept"
          elif systemctl is-active --quiet nftables; then
            service=nftables
            rule="sudo nft insert rule inet nixos-fw input-allow udp dport { 45454, 50674 } accept"
          fi
          if [ -n "$rule" ]; then
            script=$(systemctl show -p ExecStart --value "$service" | grep -oE '/nix/store/[^ ;]+' | head -n1)
            files=$( { echo "$script"; grep -oE '/nix/store/[^ ";]+' "$script" 2>/dev/null; } | sort -u)
            is_open=0
            for d in $files; do
              [ -f "$d" ] && grep -q 45454 "$d" && grep -q 50674 "$d" && is_open=1 && break
            done
            if [ "$is_open" = 0 ]; then
              echo "  Achtung: Die NixOS-Firewall laesst UDP 45454 und 50674 nicht zu. Dann findet die"
              echo "  Suche keine Amps (feste Adressen mit --cvr/--ipd gehen trotzdem). Bis zum naechsten"
              echo "  Neustart der Firewall:"
              echo
              echo "$rule" | sed 's/^ */    /'
              echo
              echo "  Dauerhaft: programs.ampsteuerung.openFirewall = true; (Modul dieses Flakes)"
              echo "  oder networking.firewall.allowedUDPPorts = [ 45454 50674 ];"
              echo
            fi
          fi
        fi )
      '';
    in
    {
      packages = forAll (pkgs: rec {
        ampsteuerung = pkgs.stdenvNoCC.mkDerivation {
          pname = "ampsteuerung";
          inherit version;
          src = ./.;
          nativeBuildInputs = [ pkgs.makeWrapper pkgs.copyDesktopItems ];
          desktopItems = [ (pkgs.makeDesktopItem {
            name = "ampsteuerung";
            desktopName = "Ampsteuerung";
            comment = "CVR DSP-3004 und LAB.gruppen IPD2400";
            exec = "ampsteuerung";
            icon = "ampsteuerung";
            categories = [ "AudioVideo" "Audio" ];
          }) ];
          dontBuild = true;
          installPhase = ''
            runHook preInstall
            mkdir -p $out/share/ampsteuerung
            cp programm/*.py programm/*.html $out/share/ampsteuerung/
            cp -r programm/ui programm/ampcontrol $out/share/ampsteuerung/
            install -Dm644 pakete/amp.png $out/share/icons/hicolor/256x256/apps/ampsteuerung.png
            install -Dm644 LICENSE LIESMICH.txt -t $out/share/doc/ampsteuerung
            # The Nix store is read-only: data and presets are in the home folder
            makeWrapper ${pkgs.python3}/bin/python3 $out/bin/ampsteuerung \
              --run 'export AMPSTEUERUNG_DATEN="''${AMPSTEUERUNG_DATEN:-''${XDG_DATA_HOME:-$HOME/.local/share}/ampsteuerung}"' \
              --run 'mkdir -p "$AMPSTEUERUNG_DATEN"' \
              --set PYTHONDONTWRITEBYTECODE 1 \
              --add-flags $out/share/ampsteuerung/ampsteuerung.py
            runHook postInstall
          '';
          meta = {
            description = "Steuerung fuer CVR DSP-3004 und LAB.gruppen IPD2400";
            homepage = "https://mcfadden.de/tools/ampsteuerung/";
            license = lib.licenses.agpl3Plus;
            mainProgram = "ampsteuerung";
            platforms = lib.platforms.unix;
          };
        };
        # Only programm/ and test/, so that changes in web/ or android/ do not cause a new build
        demo = (scripts pkgs (toString (lib.fileset.toSource {
          root = ./.;
          fileset = lib.fileset.unions [ ./programm ./test ];
        }))).demo;
        default = ampsteuerung;
      });

      apps = forAll (pkgs:
        let
          p = self.packages.${pkgs.stdenv.hostPlatform.system};
          app = drv: description: { type = "app"; program = lib.getExe drv; meta = { inherit description; }; };
        in
        {
          default = app p.ampsteuerung "Ampsteuerung starten, Oberflaeche auf http://localhost:8770";
          demo = app p.demo "Ampsteuerung mit simulierten Amps, Oberflaeche auf http://localhost:8780";
        });

      devShells = forAll (pkgs:
        let
          s = scripts pkgs ''"''${AMP_ROOT:-$(git rev-parse --show-toplevel 2>/dev/null || pwd)}"'';
          tool = name: text: pkgs.writeShellApplication {
            inherit name text;
            runtimeInputs = [ pkgs.python3 pkgs.git pkgs.zip ];
          };
        in
        {
          default = pkgs.mkShellNoCC {
            packages = [
              pkgs.python3
              pkgs.git
              pkgs.zip
              s.start
              s.demo
              (tool "amp-test" ''
                W="''${AMP_ROOT:-$(git rev-parse --show-toplevel 2>/dev/null || pwd)}"
                cd "$W/test"
                if [ $# -eq 0 ]; then
                  # Tests of the user interface need Playwright and /usr/bin/google-chrome
                  mapfile -t without_browser < <(grep -L "^from browser" t_*.py)
                  set -- "''${without_browser[@]}"
                fi
                failed=0
                for t in "$@"; do
                  t=''${t%.py}; echo "== $t"
                  python3 "$t.py" || failed=1
                done
                exit $failed
              '')
              (tool "amp-pakete" ''
                W="''${AMP_ROOT:-$(git rev-parse --show-toplevel 2>/dev/null || pwd)}"
                exec bash "$W/pakete/packen.sh" "$@"
              '')
            ];
            shellHook = ''
              export AMP_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
              export PYTHONDONTWRITEBYTECODE=1
              ${help}
              ${firewall}
            '';
          };
        });

      # NixOS: programs.ampsteuerung = { enable = true; openFirewall = true; };
      nixosModules.default = { config, lib, pkgs, ... }:
        let cfg = config.programs.ampsteuerung; in
        {
          options.programs.ampsteuerung = {
            enable = lib.mkEnableOption "Ampsteuerung";
            openFirewall = lib.mkOption {
              type = lib.types.bool;
              default = false;
              description = "UDP 45454 (Antworten der CVR) und 50674 (Ansagen der IPD) zulassen, sonst werden Amps nicht von selbst gefunden.";
            };
            freigabe = lib.mkOption {
              type = lib.types.bool;
              default = false;
              description = "TCP 8771 zulassen: Freigabe fuer Handy und Tablet, einzuschalten im Programm.";
            };
          };
          config = lib.mkIf cfg.enable {
            environment.systemPackages = [ self.packages.${pkgs.stdenv.hostPlatform.system}.default ];
            networking.firewall.allowedUDPPorts = lib.mkIf cfg.openFirewall [ 45454 50674 ];
            networking.firewall.allowedTCPPorts = lib.mkIf cfg.freigabe [ 8771 ];
          };
        };
    };
}
