# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · AGPL-3.0-or-later
{
  description = "Ampsteuerung: Steuerung fuer CVR DSP-3004 und LAB.gruppen IPD2400";

  inputs.nixpkgs.url = "https://channels.nixos.org/nixos-26.11/nixexprs.tar.zst";

  outputs = { self, nixpkgs }:
    let
      lib = nixpkgs.lib;
      systems = [ "x86_64-linux" "aarch64-linux" "x86_64-darwin" "aarch64-darwin" ];
      forAll = f: lib.genAttrs systems (s: f nixpkgs.legacyPackages.${s});
      # Version steht nur an einer Stelle: im Programm selbst
      version = builtins.head (builtins.match ".*\nVERSION = \"([0-9.]+)\".*"
        (builtins.readFile ./programm/ampsteuerung.py));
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
            cp programm/*.py programm/*.html programm/vorlage.* $out/share/ampsteuerung/
            install -Dm644 pakete/amp.png $out/share/icons/hicolor/256x256/apps/ampsteuerung.png
            install -Dm644 LICENSE LIESMICH.txt -t $out/share/doc/ampsteuerung
            # Der Nix-Store ist schreibgeschuetzt: Daten und Presets liegen beim Benutzer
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
        default = ampsteuerung;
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
