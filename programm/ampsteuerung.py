#!/usr/bin/env python3
# Ampsteuerung - control program for CVR DSP-3004 and IPD 2400
# Copyright (C) 2026 Tobias McFadden
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published
# by the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.
"""ampsteuerung.py 1.4 - Uebersicht, einzelne Amps und Setup fuer CVR DSP-3004 und IPD2400 in einem Programm.

  python3 ampsteuerung.py                 oeffnet http://localhost:8770
  python3 ampsteuerung.py --netz          gleich im Netz freigeben (geht auch in der Oberflaeche unter Programm)
  python3 ampsteuerung.py --cvr IP --ipd IP      feste Adressen zusaetzlich zur automatischen Suche

Python 3.8 oder neuer, keine Zusatzpakete. CVR-Software und IntelliDrive muessen zu sein. Beendet wird in der Oberflaeche.
Eigene Daten (Gruppen, Messwerte, Sicherungen, Passwort) liegen im Ordner daten.
"""

import argparse
import base64
import hashlib
import hmac
import http.server
import io
import json
import os
import re
import secrets
import signal
import socket
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
import webbrowser
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import formate as F  # noqa: E402
import geraete as G
import live as L
import netz as N
from regie import Regie

VERSION = "3.1"
HIER = os.path.dirname(os.path.abspath(__file__))
ORT = (
    os.environ.get("AMPSTEUERUNG_DATEN") or HIER
)  # eigener Ordner fuer Daten und Presets, wenn der Programmordner schreibgeschuetzt ist (NixOS)
DATEN = os.path.join(ORT, "daten")
BIB = os.path.join(ORT, "bibliothek")
MESS = os.path.join(DATEN, "messungen")
AMPS = os.path.join(BIB, "Ampsicherungen")
ENDUNG = (".sd", ".sl", ".eq8", ".icpreset", ".json")


class Auftrag:
    """Es laeuft immer nur ein Auftrag am Amp. Die Seite fragt den Fortschritt ab."""

    def __init__(self):
        self.schloss, self.nr, self.stand = threading.Lock(), 0, {"nr": 0, "fertig": True}

    def start(self, f):
        with self.schloss:
            if not self.stand["fertig"]:
                raise F.Fehler("Es läuft noch ein Auftrag am Amp")
            self.nr += 1
            self.stand = s = {"nr": self.nr, "fertig": False, "text": "Verbinde", "anteil": 0}

        def melden(text, anteil=0):
            s.update(text=text, anteil=round(max(0, min(1, anteil)), 2))

        def lauf():
            try:
                s["ergebnis"] = f(melden)
            except (F.Fehler, G.Fehler) as x:
                s["fehler"] = str(x)
            except BaseException as x:  # noqa: BLE001  der Auftrag darf nie haengen bleiben
                traceback.print_exc()
                s["fehler"] = "Unerwarteter Fehler: %s" % (str(x) or type(x).__name__)
            s["fertig"] = True

        threading.Thread(target=lauf, daemon=True).start()
        return {"nr": self.nr}


AUFTRAG = Auftrag()


def pfad(rel, ordner=BIB):
    """Nur innerhalb des Ordners, nie ausserhalb."""
    p = os.path.realpath(os.path.join(ordner, str(rel)))
    if not p.startswith(os.path.realpath(ordner) + os.sep) or not p.lower().endswith(ENDUNG):
        raise F.Fehler("Pfad nicht erlaubt")
    return p


def liste(ordner):
    r = []
    for w, _, ds in os.walk(ordner):
        for d in ds:
            if d.lower().endswith(ENDUNG):
                p = os.path.join(w, d)
                r.append(
                    {
                        "pfad": os.path.relpath(p, ordner).replace(os.sep, "/"),
                        "zeit": time.strftime(
                            "%d.%m.%Y %H:%M", time.localtime(os.path.getmtime(p))
                        ),
                    }
                )
    return sorted(r, key=lambda x: x["pfad"].lower())


def bib_packen():
    """Die ganze Bibliothek als ZIP, zum Weitergeben an andere Techniker."""
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for x in liste(BIB):
            if not x["pfad"].startswith("Ampsicherungen/"):
                z.write(os.path.join(BIB, x["pfad"]), "bibliothek/" + x["pfad"])
    return b.getvalue()


def bib_einlesen(b):
    """ZIP mit Presets uebernehmen. Jede Datei wird vorher geprueft, abweichende vorhandene bleiben als .alt liegen."""
    r = {"neu": 0, "ersetzt": 0, "gleich": 0, "uebergangen": []}
    try:
        z = zipfile.ZipFile(io.BytesIO(b))
        infos = [i for i in z.infolist() if not i.is_dir()]
    except (zipfile.BadZipFile, ValueError):
        raise F.Fehler("Das ist keine ZIP-Datei")
    if len(infos) > 2000 or sum(i.file_size for i in infos) > 60_000_000:
        raise F.Fehler("Die ZIP-Datei ist zu groß")
    for i in infos:
        n = i.filename.replace("\\", "/")
        n = n.split("bibliothek/", 1)[1] if "bibliothek/" in n else n
        if not n.lower().endswith(ENDUNG) or n.startswith("__MACOSX"):
            continue
        try:
            if "/" not in n:
                n = "Eigene/" + n
            p, neu = pfad(n), z.read(i)
            F.laden(os.path.basename(n), neu)
        except Exception:  # noqa: BLE001  eine kaputte Datei darf die anderen nicht aufhalten
            r["uebergangen"].append(n)
            continue
        if os.path.exists(p):
            with open(p, "rb") as f:
                if f.read() == neu:
                    r["gleich"] += 1
                    continue
            os.replace(p, p + ".alt")
            r["ersetzt"] += 1
        else:
            r["neu"] += 1
        schreiben(p, neu)
    if not r["neu"] + r["ersetzt"] + r["gleich"]:
        raise F.Fehler("In der ZIP-Datei ist kein lesbares Preset")
    return r


def dateiname(n):
    n = re.sub(r"[^\w .+-]", "_", str(n)).strip(" .")[:60]
    if not n:
        raise F.Fehler("Bitte einen Namen eingeben")
    return n


def amp_ziel(d):
    t, ip = d.get("amp"), str(d.get("ip", ""))
    if t not in G.KLASSE or not re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", ip):
        raise F.Fehler("Bitte einen Amp wählen")
    return t, ip


def schreiben(p, b):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".neu", "wb") as f:
        f.write(b)
    os.replace(p + ".neu", p)


def messungen():
    r = {}
    for x in liste(MESS):
        try:
            with open(pfad(x["pfad"], MESS), encoding="utf-8") as f:
                m = json.load(f)
            if m.get("format") == F.MESSUNG:
                r[x["pfad"][:-5]] = m
        except (ValueError, OSError):
            pass
    return r


class Zugang:
    """Ein Passwort fuer Techniker, sonst nichts. Ohne Passwort ist alles offen. Vergessen: Datei daten/zugang.json loeschen."""

    DATEI = os.path.join(DATEN, "zugang.json")
    DAUER = 12 * 3600

    def __init__(self):
        self.lock, self.marken, self.fehl, self.bis = threading.Lock(), {}, 0, 0.0
        try:
            with open(self.DATEI, encoding="utf-8") as f:
                d = json.load(f)
            self.salz, self.hash = bytes.fromhex(d["salz"]), bytes.fromhex(d["hash"])
        except FileNotFoundError:
            self.salz = self.hash = None

    def _rechnen(self, pw, salz):
        return hashlib.pbkdf2_hmac("sha256", pw.encode(), salz, 200000)

    def frei(self, marke):
        with self.lock:
            return self.hash is None or self.marken.get(marke, 0) > time.time()

    def anmelden(self, pw):
        with self.lock:
            if time.time() < self.bis:
                raise F.Fehler(
                    "Zu viele Versuche. Bitte %d Sekunden warten." % (self.bis - time.time() + 1)
                )
            if self.hash is None or not hmac.compare_digest(
                self._rechnen(pw, self.salz), self.hash
            ):
                self.fehl += 1
                self.bis = time.time() + (30 if self.fehl % 5 == 0 else 1)
                raise F.Fehler("Das Passwort stimmt nicht")
            self.fehl = 0
            return self._marke()

    def _marke(self):
        m = secrets.token_urlsafe(24)
        self.marken = {k: t for k, t in self.marken.items() if t > time.time()}
        self.marken[m] = time.time() + self.DAUER
        return m

    def setzen(self, pw):
        """Leer = Passwort entfernen. Alle anderen Geraete muessen sich danach neu anmelden."""
        if pw and not 4 <= len(pw) <= 64:
            raise F.Fehler("Passwort: 4 bis 64 Zeichen")
        with self.lock:
            self.marken = {}
            if not pw:
                if os.path.exists(self.DATEI):
                    os.remove(self.DATEI)
                self.salz = self.hash = None
                return ""
            salz = secrets.token_bytes(16)
            h = self._rechnen(pw, salz)
            schreiben(self.DATEI, json.dumps({"salz": salz.hex(), "hash": h.hex()}).encode())
            self.salz, self.hash = salz, h
            return self._marke()

    def abmelden(self, marke):
        with self.lock:
            self.marken.pop(marke, None)


ZUGANG = Zugang()
LIVE = {"x": None, "lock": threading.Lock()}


class Anlage:
    """Alle Amps, dauernd beobachtet. Neue werden von selbst gefunden, bekannte gemerkt, damit ein fehlender auffaellt."""

    DATEI = os.path.join(DATEN, "anlage.json")

    def __init__(self, test=None):
        self.test, self.halt, self.lock = test, threading.Event(), threading.RLock()
        self.amps, self.faeden, self.sucht, self.fehler = [], [], False, ""
        self.regie = Regie([], DATEN)
        self.zugang = N.Zugang(G.PORTS["pc"], G.PORTS["cvr"])
        G.VERBINDEN = self.zugang
        self.lauscher, self.t0 = None, time.time()
        if G.PORTS["ansage"]:
            self.lauscher = N.Lauscher()
            G.L.suchen = (
                self.lauscher.suchen
            )  # auch Setup und Dauerverbindung nehmen den gemeinsamen Zuhoerer

    def liste(self):
        return self.amps

    def dazu(self, typ, ip, name="?"):
        with self.lock:
            if any(a.typ == typ and a.ip == ip for a in self.amps):
                return False
            a = L.Cvr(ip) if typ == "CVR" else L.Ipd(ip, G.PORTS["ipd"], G.PORTS["ansage"])
            a.name_alt = name
            self.regie.amp_dazu(a)
            self.amps = self.amps + [a]
            if typ == "IPD":
                threading.Thread(target=a.lauf, daemon=True).start()
            return True

    def weg(self, a):
        with self.lock:
            a.ende = True
            self.amps = [x for x in self.amps if x is not a]
            self.regie.amp_weg(a)
            self.merken()

    def finde(self, typ, ip):
        return next((a for a in self.amps if a.typ == typ and a.ip == ip), None)

    def merken(self):
        d = [
            {"typ": a.typ, "ip": a.ip, "name": a.name if a.name != "?" else a.name_alt}
            for a in self.amps
            if a.letzte or a.name_alt != "?" or getattr(a, "von_hand", False)
        ]
        if d != getattr(self, "gemerkt", None):
            schreiben(self.DATEI, json.dumps(d, ensure_ascii=False, indent=1).encode())
            self.gemerkt = d

    def start(self, fest):
        try:
            with open(self.DATEI, encoding="utf-8") as f:
                for x in json.load(f):
                    if x["typ"] in G.KLASSE:
                        self.dazu(x["typ"], x["ip"], x.get("name", "?"))
        except (OSError, ValueError, KeyError, TypeError):
            pass
        for t, ip in fest:
            self.dazu(t, ip)
        for f in (
            (
                L.cvr_lauf,
                (lambda: [a for a in self.amps if a.typ == "CVR"], self.zugang, self.halt),
            ),
            (L.aufzeichnen, (self.liste, self.regie, DATEN, self.halt)),
            (self._suchlauf, ()),
        ):
            threading.Thread(target=f[0], args=f[1], daemon=True).start()

    einzeln = 0

    def suchen(self):
        """Fragt einmal alle Netze. Stoert die laufende Beobachtung nicht."""
        fehler = []
        self.sucht = True
        try:
            if self.lauscher:
                if self.lauscher.fehler:
                    fehler.append(self.lauscher.fehler)
                for ip, a in self.lauscher.alle().items():
                    if a.get("typ_bekannt"):
                        self.dazu("IPD", ip)
            try:
                if G.PORTS["ansage"]:
                    da = G.C.suchen(self.zugang(), 1.2)
                    if not da and not any(a.typ == "CVR" for a in self.amps) and self.einzeln < 5:
                        self.einzeln += 1  # Rundruf kommt nicht durch: jede Adresse einzeln fragen (REVIEW R-73)
                        da = G.C.einzeln_suchen(self.zugang())
                    for ip, x in da.items():
                        self.dazu("CVR", ip, x.get("name") or "?")
            except (SystemExit, OSError) as f:
                fehler.append(str(f))
        finally:
            self.sucht, self.fehler = False, " ".join(fehler)
        self.merken()

    def _suchlauf(self):
        anfang = time.time()
        while not self.halt.is_set():
            try:
                self.suchen()
            except Exception as f:  # noqa: BLE001
                self.fehler = str(f)
            da = any(a.letzte for a in self.amps)
            self.halt.wait(4 if not da or self.fehler or time.time() - anfang < 20 else 30)

    def stand(self):
        r = []
        for a in self.amps:
            x = a.stand()
            if x["name"] == "?":
                x["name"] = a.name_alt if a.name_alt != "?" else ""
            q = getattr(a, "eigen", None)
            if q and q[1] and (a.gelesen if a.typ == "CVR" else a.bereit) and not a.leih:
                q[0] = q[0] or a.preset
                if q[0] == a.preset:
                    x["preset"] = q[1] + " (vom PC)"
                else:
                    a.eigen = None
            r.append(x)
        return {
            "version": VERSION,
            "amps": r,
            "regie": self.regie.stand(),
            "sucht": self.sucht,
            "fehler": self.fehler,
            "ohne_ipd": bool(
                self.lauscher
                and not self.lauscher.da
                and time.time() - self.t0 > 15
                and not any(a.typ == "IPD" and a.letzte for a in self.amps)
            ),
            "auftrag": {k: AUFTRAG.stand.get(k) for k in ("fertig", "text", "anteil")},
            "adresse": ADRESSE,
            "netz": FREIGABE.s is not None,
        }

    def schluss(self, zurueck):
        """Verbindungen sauber trennen. zurueck: alles, was hier verstellt wurde, vorher auf den Anfang."""
        offen = []
        if live():
            live().stop()
        if zurueck:
            for a in self.amps:
                if a.vorb:
                    a.befehl = 5
                    while a.vorb:
                        time.sleep(0.05)
                a.zurueck()
            t = time.time() + 15
            while time.time() < t and any(a.offen() for a in self.amps):
                time.sleep(0.1)
            offen = [
                a.anzeige()
                for a in self.amps
                if a.start and (a.stand()["warten"] or a.stand()["fehler"])
            ]
        self.regie.schreiben(True)
        self.merken()
        self.halt.set()
        for a in self.amps:
            a.ende = True
        for a in self.amps:
            if a.typ == "IPD":
                a.frei.wait(3)
        self.zugang.schluss()
        return offen


ANLAGE = None
ADRESSE = []
# Was ein Auftrag im Amp hinterlaesst: nur gelesen, Ausgaenge danach stumm, oder ein anderes Preset
ART = {
    "dokument": "lesen",
    "namen": "lesen",
    "geraet": "lesen",
    "strom": "mute",
    "sichern": "mute",
    "laden": "preset",
    "uebertragen": "preset",
    "speichern": "preset",
    "zurueck": "mute",
}


def am_amp(typ, ip, was, m, **p):
    """Auftrag des Setups an einem Amp. Die Beobachtung dieses Amps pausiert so lange, alle anderen laufen weiter."""
    name = (
        was
        if isinstance(was, str)
        else {"amp_sichern": "sichern", "amp_zurueck": "zurueck"}[was.__name__]
    )
    art = "lesen" if name == "strom" and p.get("an") is None else ART[name]
    a = ANLAGE.finde(typ, ip)
    if not a:
        return G.ausfuehren(typ, ip, was, m, **p)
    mute = dict(a.vor_standby or a.mute_danach()) if name == "strom" and p.get("an") else None
    if name == "strom" and p.get("an") is False and not a.standby:
        a.vor_mute = {
            q: a.soll.get(q, w) for q, w in a.ist.items() if q.startswith("mute") and w is not None
        }
    try:
        with a.leihen(art):
            r = G.ausfuehren(typ, ip, was, m, **p)
            if name == "geraet" and p.get("name") is not None:
                a.name = a.name_alt = r["name"]
            if name == "uebertragen":
                a.eigen = [
                    None,
                    str((p.get("d") or {}).get("name") or ""),
                ]  # die CVR nennt weiter den alten Platz
            elif ART[name] == "preset":
                a.eigen = None
    except RuntimeError as f:
        raise G.Fehler(str(f))
    if name == "dokument" and getattr(a, "eigen", None) and a.eigen[1]:
        r["name"] = a.eigen[1]  # vom PC uebertragen: der Amp nennt weiter den alten Platz
    if (
        mute is not None
    ):  # jetzt oeffnen, was vorher offen war; das Senden mit Ruecklesen macht die Beobachtung
        with a.schloss:
            r["auf"] = sorted(int(q[5:]) + 1 for q, w in mute.items() if not w)
            for q, w in mute.items():
                if not w:
                    a.soll[q], a.versuche[q] = 0, 0
            a.vor_mute = None
    if art != "lesen":
        ANLAGE.regie.notiz(
            "%s: %s"
            % (
                a.anzeige(),
                {
                    "strom": "eingeschaltet"
                    + (
                        ", offen: " + ", ".join(map(str, r.get("auf") or []))
                        if r.get("auf")
                        else ", alles stumm"
                    )
                    if p.get("an")
                    else "Standby",
                    "sichern": "ganz gesichert, danach stumm",
                    "laden": "Platz %s geladen" % p.get("platz"),
                    "uebertragen": "Preset übertragen",
                    "speichern": "Platz %s gespeichert" % p.get("platz"),
                    "zurueck": "Sicherung zurückgespielt",
                }[name],
            )
        )
    return r


def bedienen(weg, d):
    """Alles, was waehrend der Veranstaltung gebraucht wird. Liefert Fehlertext oder None."""
    R = ANLAGE.regie
    if weg in ("/setzen", "/power", "/anlage/weg"):
        a = next((a for a in ANLAGE.amps if "%s %s" % (a.typ, a.ip) == d.get("amp")), None)
        if not a:
            return "Amp gibt es nicht"
        if weg == "/anlage/weg":
            if a.letzte and time.perf_counter() - a.letzte < 5:
                return "Dieser Amp ist gerade da. Entfernen geht nur, wenn er fehlt"
            return ANLAGE.weg(a)
        if a.leih:
            return "Am Amp läuft gerade ein Auftrag aus dem Setup"
        if weg == "/setzen":
            if not str(d.get("p")).startswith(("gain/", "mute/")):
                return "nur Pegel und Mute, EQ geht über die Gruppen oder das Setup"
            return R.einzeln("%s %s" % (a.typ, a.ip), str(d["p"]), R._zahl(d.get("wert")))
        if a.typ != "IPD":
            return "Die CVR schaltet über einen Auftrag"
        a.befehl = 5 if d.get("an") else 4
        return None
    return {
        "/gruppe/eq": lambda: R.eq(d["gruppe"], d),
        "/gruppe/gain": lambda: R.gain(d["gruppe"], d["wert"]),
        "/gruppe/balance": lambda: R.balance(d["gruppe"], d["wert"]),
        "/gruppe/eingang": lambda: R.eingang_ein(d["gruppe"]),
        "/gruppe/mute": lambda: R.mute(d["gruppe"], bool(d["an"])),
        "/gruppen": lambda: R.gruppen_setzen(d["gruppen"]),
        "/sperre": lambda: R.sperren(bool(d["an"])),
        "/nachsenden": R.nachsenden,
        "/undo": R.undo,
        "/redo": lambda: R.undo(True),
        "/alles/stumm": lambda: R.alle_stumm(bool(d["an"])),
        "/stand/speichern": lambda: R.stand_speichern(d["name"]),
        "/stand/laden": lambda: R.stand_laden(d["name"]),
        "/zurueck": R.alles_zurueck,
    }[weg]()


BEDIENEN = {
    "/setzen",
    "/power",
    "/anlage/weg",
    "/gruppe/eq",
    "/gruppe/gain",
    "/gruppe/balance",
    "/gruppe/mute",
    "/gruppe/eingang",
    "/gruppen",
    "/sperre",
    "/nachsenden",
    "/undo",
    "/redo",
    "/alles/stumm",
    "/stand/speichern",
    "/stand/laden",
    "/zurueck",
}


class Freigabe:
    """Zweite Tuer fuer Handys und andere Rechner, ein- und ausschaltbar im Betrieb."""

    DATEI = os.path.join(DATEN, "einstellungen.json")

    def __init__(self):
        self.s, self.port = None, 0

    def lesen(self):
        try:
            with open(self.DATEI, encoding="utf-8") as f:
                return bool(json.load(f).get("netz"))
        except (OSError, ValueError, AttributeError):
            return False

    def setzen(self, an, merken=True):
        if an and not self.s:
            try:
                self.s = http.server.ThreadingHTTPServer(("0.0.0.0", self.port), Seite)
            except OSError as f:
                raise F.Fehler("Port %d ist belegt: %s" % (self.port, f))
            self.s.daemon_threads = True
            threading.Thread(target=self.s.serve_forever, daemon=True).start()
        elif not an and self.s:
            s, self.s = self.s, None
            threading.Thread(target=lambda: (s.shutdown(), s.server_close()), daemon=True).start()
        ADRESSE[:] = eigene_adressen(self.port) if an else []
        if merken:
            schreiben(self.DATEI, json.dumps({"netz": bool(an)}).encode())


FREIGABE = Freigabe()


def eigene_adressen(port):
    r = []
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            r.append(ip)
    except OSError:
        pass
    for ziel in (
        "10.255.255.255",
        "192.168.255.255",
        "169.254.255.255",
    ):  # sendet nichts, zeigt nur den eigenen Anschluss (Linux)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((ziel, 1))
            r.append(s.getsockname()[0])
        except OSError:
            pass
        s.close()
    return ["http://%s:%d" % (ip, port) for ip in dict.fromkeys(r) if not ip.startswith("127.")]


def live():
    x = LIVE["x"]
    return x if x and not x.ende else None


def live_doc():
    r = dict(live().dokument())
    a = ANLAGE.finde("CVR", r["ip"])
    if a:
        r["name"], q = a.name if a.name != "?" else "", getattr(a, "eigen", None)
        if q and q[1]:  # vom PC uebertragen: der Amp nennt weiter den alten Platz
            r["doc"], r["anfang"] = {**r["doc"], "name": q[1]}, {**r["anfang"], "name": q[1]}
    return r


def live_tun(weg, d):
    if weg == "/live/start":
        t, ip = amp_ziel({"amp": "CVR", "ip": d["ip"]})
        with LIVE["lock"]:
            if live():
                if live().ip != ip:
                    raise F.Fehler("Live läuft schon mit %s" % live().ip)
            else:
                if not AUFTRAG.stand["fertig"]:
                    raise F.Fehler("Es läuft noch ein Auftrag am Amp")
                LIVE["x"] = G.LiveCvr(ip)
                a = ANLAGE.finde("CVR", ip)
                if a:
                    a.setup_live = True
        return live_doc()
    x = live()
    if weg == "/live/ende":
        if x:
            x.stop()
            for a in ANLAGE.amps:
                a.setup_live = False
        return {"ok": True}
    if not x:
        raise F.Fehler("Live ist beendet")
    if weg == "/live/setzen":
        return {"nr": x.setzen(d["preset"], d["nr"], bool(d.get("ja")))}
    if weg == "/live/doc":
        return live_doc()
    raise F.Fehler("unbekannt")


def tun(weg, d):
    if weg in BEDIENEN:
        f = bedienen(weg, d)
        if f:
            raise F.Fehler(f)
        return {"ok": True}
    if weg == "/stand/vergleich":
        return {"zeilen": ANLAGE.regie.stand_vergleich(d["name"])[0]}
    if weg == "/netz":
        FREIGABE.setzen(bool(d["an"]))
        return {"ok": True}
    if weg == "/anlage/suchen":
        ANLAGE.suchen()
        return {"ok": True, "fehler_suche": ANLAGE.fehler}
    if weg == "/anlage/ip":
        t, ip = amp_ziel(d)
        ANLAGE.dazu(t, ip)
        ANLAGE.finde(t, ip).von_hand = True
        ANLAGE.merken()  # sofort, nicht erst beim naechsten Suchlauf
        return {"ok": True}
    if weg == "/bib/einlesen":
        return bib_einlesen(base64.b64decode(d["daten"]))
    if weg == "/laden":
        return F.laden(str(d["name"]), base64.b64decode(d["daten"]))
    if weg == "/bib/laden":
        p = pfad(d["pfad"], G.SICHER if d.get("sicherung") else BIB)
        with open(p, "rb") as f:
            return F.laden(os.path.basename(p), f.read(), d.get("fuer"))
    if weg == "/bib/box":
        n = dateiname(d["name"])
        p = pfad(os.path.join("Boxen", n + ".json"))
        alt = None
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                alt = json.load(f)
            if not d.get("ersetzen"):
                return {"vorhanden": n, "fassungen": sorted(alt.get("fassungen", {}))}
        x, h = (
            F.box_bauen(
                n, d["amp"], d["daten"], alt, d.get("messung"), d.get("notiz"), von_hand=True
            ),
            "",
        )
        if d["amp"] == "CVR":  # die CVR-Fassung fuehrt, der IPD wird daraus berechnet
            if x["fassungen"].get("IPD", {}).get("von_hand"):
                h = "Die IPD-Fassung wurde von Hand geändert und bleibt, bitte vergleichen"
            else:
                k, w = F.kanal_wandeln(F.box_lesen(x, "CVR")["daten"], "CVR", "IPD")
                x = F.box_bauen(n, "IPD", {**k, "name": n[:16]}, x)
                h = "; ".join(["IPD-Fassung neu berechnet"] + w)
        schreiben(p, json.dumps(x, ensure_ascii=False, indent=1).encode())
        return {"gespeichert": "Boxen/" + n, "hinweis": h}
    if weg == "/messung/speichern":
        n = dateiname(d["box"])
        p = pfad(n + ".json", MESS)
        if os.path.exists(p) and not d.get("ersetzen"):
            return {"vorhanden": n}
        m = F.messung_bauen(
            n,
            d["teile"],
            d.get("amp", ""),
            d.get("abstand_cm") or 0,
            str(d.get("notiz", ""))[:500],
            d.get("zeitreferenz"),
        )
        schreiben(p, json.dumps(m, ensure_ascii=False).encode())
        return {"gespeichert": n, "punkte": len(m["punkte"])}
    if weg == "/messung/loeschen":
        p = pfad(dateiname(d["box"]) + ".json", MESS)
        os.replace(p, p + ".alt")  # nicht vernichten, nur ausblenden
        return {"ok": True}
    if weg in ("/speichern", "/bib/speichern"):
        if "teil" in d:
            b = F.eigen_schreiben(
                {"teil": d["teil"], "amp": d["amp"], "name": d["name"], "daten": d["daten"]}
            )
            F.eigen_lesen(b)
            e = "json"
        else:
            b, e = F.speichern(d["preset"], d["art"], int(d.get("kanal", 0)))
        n = dateiname(d["name"]) + "." + e
        if weg == "/speichern":
            return {"name": n, "daten": base64.b64encode(b).decode()}
        p = pfad(os.path.join("Eigene", n))
        if os.path.exists(p) and not d.get("ersetzen"):
            return {"vorhanden": n}
        schreiben(p, b)
        return {"gespeichert": "Eigene/" + n}
    if weg == "/neu":
        amp = d["amp"]
        with open(
            os.path.join(HIER, "vorlage.sd" if amp == "CVR" else "vorlage.icpreset"), "rb"
        ) as f:
            x = F.cvr_lesen(f.read(), "Neu") if amp == "CVR" else F.ic_lesen(f.read(), "Neu")
        if amp == "CVR":
            x["kanaele"] = [F.neutral() for _ in range(4)]
            for i, k in enumerate(x["kanaele"]):
                k["mix"] = [{"an": q == i, "db": 0.0} for q in range(4)]
        else:
            for k in x["kanaele"]:
                e, m, s = k["ein"], k["mix"], k["schutz"]
                k.update(F.neutral("IPD"), ein=e, mix=m, schutz=s)
        return {"preset": x}
    if weg == "/wandeln":
        k, h = F.kanal_wandeln(d["kanal"], d["von"], d["nach"])
        return {"kanal": k, "hinweise": h}
    if weg == "/pruefen":
        x = d["preset"]
        [F.cvr_werte(k, i) for i, k in enumerate(x["kanaele"])] if x["amp"] == "CVR" else F.ipd_roh(
            x
        )
        return {"ok": True}
    if weg.startswith("/live/"):
        return live_tun(weg, d)
    if weg.startswith("/amp/") and live() and live().ip == d.get("ip"):
        raise F.Fehler("Dieser Amp ist gerade live im Setup. Bitte erst Live beenden.")
    if weg == "/amps":

        def suche(m):
            m("Suche Amps im Netz", 0.3)
            ANLAGE.einzeln = 0
            ANLAGE.suchen()
            return {
                "amps": [
                    {
                        "amp": a.typ,
                        "ip": a.ip,
                        "name": a.name if a.name != "?" else a.name_alt.replace("?", ""),
                    }
                    for a in ANLAGE.amps
                    if a.letzte
                ]
                + ([{"fehler": ANLAGE.fehler}] if ANLAGE.fehler else [])
            }

        return AUFTRAG.start(suche)
    if weg.startswith("/amp/"):
        t, ip = amp_ziel(d)
        was = weg[5:]
        if was == "lesen":
            return AUFTRAG.start(lambda m: {"preset": am_amp(t, ip, "dokument", m)})
        if was == "namen":
            return AUFTRAG.start(lambda m: {"namen": am_amp(t, ip, "namen", m)})
        if was == "platz":
            n = int(d["platz"])
            return AUFTRAG.start(
                lambda m: {"preset": am_amp(t, ip, "laden", m, platz=n, mute="stumm")}
            )
        if was == "strom":
            return AUFTRAG.start(
                lambda m: am_amp(
                    t, ip, "strom", m, an=None if d.get("an") is None else bool(d["an"])
                )
            )
        if was == "geraet":
            return AUFTRAG.start(
                lambda m: am_amp(t, ip, "geraet", m, name=d.get("name"), sperre=d.get("sperre"))
            )
        if was == "sichern":
            return AUFTRAG.start(lambda m: am_amp(t, ip, G.amp_sichern, m, ordner=AMPS))
        if was == "zurueck":
            with open(pfad(d["pfad"]), encoding="utf-8") as f:
                inhalt = json.load(f)
            wahl = [int(q) for q in d["plaetze"]]
            if (
                inhalt.get("format") != F.AMPDATEI
                or not wahl
                or any(str(q) not in inhalt["plaetze"] for q in wahl)
            ):
                raise F.Fehler("Bitte Plätze aus der Sicherung wählen")
            return AUFTRAG.start(
                lambda m: am_amp(t, ip, G.amp_zurueck, m, inhalt=inhalt, plaetze=wahl)
            )
        x = d["preset"]
        if x["amp"] != t:
            raise F.Fehler(
                "Das ist ein %s-Preset, der Amp ist ein %s. Bitte vorher umrechnen." % (x["amp"], t)
            )
        tun("/pruefen", d)
        if was == "senden":
            if d.get("mute") not in ("vorher", "stumm", "preset"):
                raise F.Fehler("Mute-Auswahl fehlt")
            return AUFTRAG.start(lambda m: am_amp(t, ip, "uebertragen", m, d=x, mute=d["mute"]))
        if was == "speichern":
            return AUFTRAG.start(
                lambda m: am_amp(
                    t,
                    ip,
                    "speichern",
                    m,
                    d=x,
                    platz=int(d["platz"]),
                    name=str(d["name"]),
                    ueberschreiben=d.get("ueberschreiben"),
                )
            )
    raise F.Fehler("unbekannter Befehl")


UI_TYPES = {".css": "text/css", ".js": "text/javascript"}


def find_ui_files():
    """Map URL to (path, content type). A fixed list, so no request can reach other files."""
    files = {}
    for folder, _, names in os.walk(os.path.join(HIER, "ui")):
        for name in names:
            path = os.path.join(folder, name)
            content_type = UI_TYPES.get(os.path.splitext(name)[1])
            if content_type:
                url = "/" + os.path.relpath(path, HIER).replace(os.sep, "/")
                files[url] = (path, content_type)
    return files


UI_FILES = find_ui_files()


class Seite(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def antwort(self, code, b, typ="application/json", marke=None):
        b = b if isinstance(b, bytes) else json.dumps(b, ensure_ascii=False).encode()
        self.send_response(code)
        for k, v in (
            ("Content-Type", typ + "; charset=utf-8"),
            ("Content-Length", str(len(b))),
            ("Cache-Control", "no-store"),
            ("X-Content-Type-Options", "nosniff"),
        ):
            self.send_header(k, v)
        if marke is not None:
            self.send_header(
                "Set-Cookie",
                "technik=%s; HttpOnly; SameSite=Strict; Path=/; Max-Age=%d"
                % (marke, Zugang.DAUER if marke else 0),
            )
        self.end_headers()
        self.wfile.write(b)

    def marke(self):
        m = re.search(r"(?:^|;\s*)technik=([\w-]+)", self.headers.get("Cookie") or "")
        return m.group(1) if m else ""

    def do_GET(self):
        w = urllib.parse.urlparse(self.path).path
        if w == "/wer":
            return self.antwort(200, {"programm": "Ampsteuerung", "version": VERSION})
        if w == "/zugang":
            return self.antwort(
                200, {"passwort": ZUGANG.hash is not None, "frei": ZUGANG.frei(self.marke())}
            )
        if (
            w not in ("/", "/setup", "/favicon.ico")
            and w not in UI_FILES
            and not ZUGANG.frei(self.marke())
        ):
            return self.antwort(401, {"fehler": "Gesperrt. Bitte als Techniker anmelden."})
        if w == "/":
            with open(os.path.join(HIER, "index.html"), "rb") as f:
                return self.antwort(200, f.read(), "text/html")
        if w == "/setup":
            with open(os.path.join(HIER, "setup.html"), "rb") as f:
                return self.antwort(200, f.read(), "text/html")
        if w in UI_FILES:
            path, content_type = UI_FILES[w]
            with open(path, "rb") as f:
                return self.antwort(200, f.read(), content_type)
        if w == "/stand":
            return self.antwort(200, ANLAGE.stand())
        if w == "/verlauf":
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("amp", [""])[0]
            a = next((a for a in ANLAGE.amps if "%s %s" % (a.typ, a.ip) == q), None)
            return self.antwort(200, {"punkte": list(a.verlauf)} if a else {"punkte": []})
        if w == "/dateien":
            return self.antwort(
                200,
                [
                    {"name": n, "kb": round(os.path.getsize(os.path.join(DATEN, n)) / 1024)}
                    for n in sorted(os.listdir(DATEN), reverse=True)
                    if n.endswith(".csv")
                ],
            )
        if w.startswith("/datei/"):
            n = os.path.basename(urllib.parse.unquote(w[7:]))
            p = os.path.join(DATEN, n)
            if not re.fullmatch(r"[\w.-]+\.csv", n) or not os.path.exists(p):
                return self.antwort(404, {"fehler": "unbekannt"})
            with open(p, "rb") as f:
                return self.antwort(200, f.read(), "text/csv")
        if w == "/bib":
            return self.antwort(
                200,
                {
                    "version": VERSION,
                    "dateien": liste(BIB),
                    "sicherungen": liste(G.SICHER)[::-1][:60],
                },
            )
        if w == "/bibliothek.zip":
            return self.antwort(200, bib_packen(), "application/zip")
        if w == "/live":
            return self.antwort(200, live().stand() if live() else {"aktiv": False})
        if w == "/messungen":
            return self.antwort(200, messungen())
        if w == "/auftrag":
            return self.antwort(200, AUFTRAG.stand)
        if w == "/favicon.ico":
            return self.antwort(200, b"", "image/x-icon")
        self.antwort(404, {"fehler": "unbekannt"})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        b = self.rfile.read(min(n, 4_000_000))
        if (
            self.headers.get("X-Amp") != "1" or n > 4_000_000
        ):  # fremde Webseiten koennen diesen Kopf nicht senden
            self.close_connection = True
            return self.antwort(403, {"fehler": "nicht erlaubt"})
        try:
            if self.path == "/anmelden":
                return self.antwort(
                    200, {"ok": True}, marke=ZUGANG.anmelden(str(json.loads(b)["passwort"]))
                )
            if not ZUGANG.frei(self.marke()):
                return self.antwort(401, {"fehler": "Gesperrt. Bitte als Techniker anmelden."})
            if self.path == "/abmelden":
                ZUGANG.abmelden(self.marke())
                return self.antwort(200, {"ok": True}, marke="")
            if self.path == "/passwort":
                return self.antwort(
                    200, {"ok": True}, marke=ZUGANG.setzen(str(json.loads(b)["neu"]))
                )
            if self.path == "/ende":
                offen = ANLAGE.schluss(bool(json.loads(b).get("zurueck")))
                self.antwort(200, {"ok": True, "offen": offen})
                threading.Timer(0.3, ENDE.set).start()
                return
            self.antwort(200, tun(self.path, json.loads(b)))
        except (F.Fehler, G.Fehler) as x:
            self.antwort(400, {"fehler": str(x)})
        except (KeyError, TypeError, ValueError, IndexError, AttributeError, OSError) as x:
            self.antwort(400, {"fehler": "Ungültige Daten: %s" % (x or type(x).__name__)})


ENDE = threading.Event()


def laeuft_schon(port):
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/wer" % port, timeout=1.5) as r:
            return json.load(r).get("programm") == "Ampsteuerung"
    except (OSError, ValueError):
        return False


def main():
    global ANLAGE
    ap = argparse.ArgumentParser(description="Ampsteuerung fuer CVR und IPD")
    ap.add_argument("--cvr", action="append", default=[])
    ap.add_argument("--ipd", action="append", default=[])
    ap.add_argument("--netz", action="store_true")
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--kein-browser", action="store_true")
    ap.add_argument("--test", help=argparse.SUPPRESS)  # "ipdport,pcport,cvrport" fuer den Simulator
    a = ap.parse_args()
    os.makedirs(DATEN, exist_ok=True)
    if sys.stdout is None or sys.stderr is None:  # Start ohne Fenster: Meldungen in eine Datei
        sys.stdout = sys.stderr = open(
            os.path.join(DATEN, "programm.log"), "a", encoding="utf-8", buffering=1
        )
    seite = "http://localhost:%d" % a.port
    if laeuft_schon(a.port):  # zweiter Start: einfach die Oberflaeche zeigen
        print("Laeuft schon:", seite)
        if not a.kein_browser:
            webbrowser.open(seite)
        return
    if a.test:
        t = [int(x) for x in a.test.split(",")]
        G.PORTS.update(ipd=t[0], pc=t[1], cvr=t[2], ansage=False)
        G.PAUSE.update(ipd=0.05, cvr=0.05)
    for o in (os.path.join(BIB, "Eigene"), MESS):
        os.makedirs(o, exist_ok=True)
    try:
        s = http.server.ThreadingHTTPServer(("127.0.0.1", a.port), Seite)
    except OSError as f:
        sys.exit("Port %d ist belegt: %s" % (a.port, f))
    s.daemon_threads = True
    FREIGABE.port = a.port + 1
    ANLAGE = Anlage(a.test)
    ANLAGE.start([("CVR", x) for x in a.cvr] + [("IPD", x) for x in a.ipd])
    threading.Thread(target=s.serve_forever, daemon=True).start()
    print("Ampsteuerung %s: %s" % (VERSION, seite), flush=True)
    if a.netz or FREIGABE.lesen():
        try:
            FREIGABE.setzen(True, False)
        except F.Fehler as f:
            print(f)
    if not a.kein_browser:
        threading.Timer(0.5, webbrowser.open, (seite,)).start()
    for n in ("SIGINT", "SIGTERM", "SIGBREAK"):
        if (
            hasattr(signal, n) and threading.current_thread() is threading.main_thread()
        ):  # in der Android-App laeuft es in einem Nebenfaden
            signal.signal(getattr(signal, n), lambda *_: ENDE.set())
    while not ENDE.wait(0.5):
        pass
    if not ANLAGE.halt.is_set():
        ANLAGE.schluss(False)  # von aussen beendet: die Amps behalten ihren Stand
    s.shutdown()


if __name__ == "__main__":
    main()
