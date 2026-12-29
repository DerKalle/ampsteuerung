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
"""regie.py 0.4 - Gruppen, Gruppen-EQ mit Alt/Neu, Rueckgaengig, Staende und Protokoll.

Kennt keine Pakete: setzt nur Soll-Werte ueber Amp.setzen(). Grenzen und Ruecklesen macht live.py.
Kanalkennung: "IPD 10.0.0.5/0" (Typ, Adresse, Kanal ab 0). Ein Kanal steckt in hoechstens einer Gruppe,
weil die Gruppen-Baender im Amp nur einmal vorhanden sind."""

import copy
import csv
import json
import os
import re
import threading
import time

BAENDER = 4
FLACH = {"hz": 1000, "db": 0.0, "q": 1.4}


def ohne_m(name):
    """CVR: "(M)" vor dem Namen heisst nur geaendert."""
    return str(name)[3:] if str(name).startswith("(M)") else str(name)


class Regie:
    def __init__(self, amps, ordner):
        self.amps, self.ordner = {"%s %s" % (a.typ, a.ip): a for a in amps}, ordner
        self.schloss = threading.RLock()
        self.gruppen, self.zurueck_liste, self.vor_liste = {}, [], []
        self.log, self.wartet = [], None
        self.sperre = False  # True: Werte festhalten, Aenderungen am Geraet zurueckschreiben
        self.pfad_gruppen = os.path.join(ordner, "gruppen.json")
        self.pfad_log = os.path.join(ordner, "protokoll.csv")
        self.pfad_staende = os.path.join(ordner, "staende")
        try:
            with open(self.pfad_gruppen, encoding="utf-8") as f:
                for n, k in json.load(f).items():
                    self.gruppen[n] = self.neue(k)
        except (OSError, ValueError, AttributeError):
            pass
        if not self.gruppen:
            self.gruppen["Alle"] = self.neue([c for a in self.amps for c in self.kanaele(a)])
        self.offen_vorher = None  # "Alles stumm": was davor offen war

    def amp_dazu(self, a):
        """Neu gefundener Amp. Solange es nur die Gruppe "Alle" gibt, kommt er dort hinein, sonst bleibt er ohne Gruppe."""
        with self.schloss:
            n = "%s %s" % (a.typ, a.ip)
            self.amps[n], a.regie = a, self
            if list(self.gruppen) == ["Alle"]:
                g = self.gruppen["Alle"]
                g["kanaele"] += [c for c in self.kanaele(n) if c not in g["kanaele"]]

    def amp_weg(self, a):
        with self.schloss:
            n = "%s %s" % (a.typ, a.ip)
            self.amps.pop(n, None)
            for g in self.gruppen.values():
                g["kanaele"] = [c for c in g["kanaele"] if not c.startswith(n + "/")]
                g["basis"] = {c: b for c, b in g["basis"].items() if not c.startswith(n + "/")}
            for l in (self.zurueck_liste, self.vor_liste):
                l.clear()
            self._gruppen_speichern()

    def versatz(self, g, c):
        """Um wie viel dB dieser Kanal gegen seinen Grundwert verschoben ist. Top/Sub: Es wird immer nur die andere Seite leiser."""
        a, k = self.amp(c)
        b = g.get("balance", 0.0)
        return g["gain"] + (min(0.0, b) if a and a.sub[k] else -max(0.0, b))

    def balance(self, name, wert):
        """+ = mehr Sub (Tops leiser), - = weniger Sub."""
        with self.schloss:
            g = self.gruppen[name]
            arten = {a.sub[k] for a, k in map(self.amp, g["kanaele"]) if a}
            if len(arten) < 2:
                return "In dieser Gruppe gibt es nicht Top und Sub"
            return self._pegel(
                name, g["gain"], round(min(12, max(-12, self._zahl(wert))), 1), "Top/Sub"
            )

    def alle_stumm(self, an):
        with self.schloss:
            w, lage = {}, {}
            for n, a in self.amps.items():
                for p in a.ist:
                    if p.startswith("mute"):
                        lage[(n, p)] = a.soll.get(p, a.ist[p])
            if an:
                for a in self.amps.values():  # auch was gerade im Standby ist, bleibt danach zu
                    a.vor_mute, a.vor_standby = None, {}
                offen = (
                    {k for k, x in lage.items() if not x} or self.offen_vorher or set()
                )  # zaehlt das letzte Mal; Doppelklick aendert nichts
                w = {k: 1 for k in lage}
            else:  # nur oeffnen, was "Alles stumm" selbst zugemacht hat und seither niemand angefasst hat
                offen = None
                w = {
                    k: 0
                    for k in lage
                    if k in (self.offen_vorher or set()) and self.amps[k[0]].soll.get(k[1]) == 1
                }
            self._merken(w, "alles stumm %.3f" % time.monotonic())
            self.offen_vorher = offen
            f = self._soll(w)
            self.notiz("Alles stumm" if an else "Alles wieder wie vor „Alles stumm“")
        return "; ".join(f) or None

    @staticmethod
    def neue(kanaele):
        return {
            "kanaele": list(kanaele),
            "seite": "A",
            "A": [dict(FLACH, hz=h) for h in (100, 400, 1600, 6400)],
            "B": [dict(FLACH, hz=h) for h in (100, 400, 1600, 6400)],
            "ein": True,
            "gain": 0.0,
            "balance": 0.0,
            "basis": {},
            "eq_benutzt": False,
        }

    def kanaele(self, name):
        return ["%s/%d" % (name, k) for k in range(self.amps[name].kanaele)]

    def amp(self, c):
        n, k = c.rsplit("/", 1)
        return self.amps.get(n), int(k)

    # ---- Protokoll ----
    def notiz(self, text, ersetzen=False):
        """ersetzen: Regler wird noch gezogen, dann zaehlt nur der letzte Wert."""
        with self.schloss:
            if not (ersetzen and self.wartet):
                self.schreiben(True)
            z = time.strftime("%d.%m.%Y %H:%M:%S")
            if ersetzen and self.wartet:
                self.log.pop()
            self.log = (self.log + [[z[11:], text]])[-200:]
            self.wartet = [z, text, time.monotonic()]

    def schreiben(self, sofort=False):
        with self.schloss:
            if self.wartet and (sofort or time.monotonic() - self.wartet[2] > 1.5):
                try:
                    with open(self.pfad_log, "a", newline="", encoding="utf-8") as f:
                        csv.writer(f, delimiter=";").writerow(self.wartet[:2])
                except OSError:
                    pass
                self.wartet = None

    # ---- Setzen ----
    def _soll(self, werte):
        """werte: {(ampname, p): wert}. Liefert Fehlertexte."""
        fehler = []
        for (n, p), w in werte.items():
            a = self.amps.get(n)
            f = a.setzen(p, w) if a else "Amp fehlt"
            if f:
                fehler.append("%s: %s" % (n, f))
        return fehler

    def _merken(self, schluessel, art):
        """Vorherigen Stand fuer Rueckgaengig ablegen. Gleiche Aktion innerhalb 1,5 s zaehlt als eine."""
        t = time.monotonic()
        z = self.zurueck_liste
        if z and z[-1]["art"] == art and t - z[-1]["t"] < 1.5:
            z[-1]["t"] = t
            eintrag, neu = z[-1], False
        else:
            eintrag, neu = (
                {
                    "art": art,
                    "t": t,
                    "werte": {},
                    "gruppen": copy.deepcopy(self.gruppen),
                    "offen": copy.copy(self.offen_vorher),
                },
                True,
            )
            z.append(eintrag)
            del z[:-100]
        self.vor_liste.clear()
        for n, p in schluessel:
            a = self.amps.get(n)
            if a and (n, p) not in eintrag["werte"]:
                w = a.soll.get(p, a.ist.get(p))
                if w is not None:
                    eintrag["werte"][(n, p)] = w
        return neu

    def _von_hand(self, schluessel):
        """Wer nach "Alles stumm" einen Kanal selbst schaltet, bestimmt ihn. "Wieder" laesst ihn dann in Ruhe."""
        if self.offen_vorher is not None:
            self.offen_vorher = (self.offen_vorher - set(schluessel)) or None

    def einzeln(self, n, p, wert):
        with self.schloss:
            a, vor = self.amps[n], list(self.vor_liste)
            neu = self._merken([(n, p)], "%s %s" % (n, p))
            f = a.setzen(p, wert)
            if f:
                if neu:
                    self.zurueck_liste.pop()
                self.vor_liste[:] = vor
                return f
            self._von_hand([(n, p)])
            if p.startswith("gain"):
                c = "%s/%s" % (n, p.split("/")[1])
                for g in self.gruppen.values():
                    if c in g["basis"]:
                        g["basis"][c] = a.soll[p] - self.versatz(g, c)
            self.notiz("%s %s = %g" % (a.anzeige(), p, a.soll[p]), not neu)
        return None

    def sperren(self, an):
        with self.schloss:
            self.sperre = an
            self.notiz(
                "Änderungen am Gerät: "
                + (
                    "gesperrt, das Programm schreibt seine Werte zurück"
                    if an
                    else "werden übernommen"
                )
            )

    def von_aussen(self, a, p, alt, neu):
        """Jemand hat am Geraet gedreht: uebernehmen, Gruppe und Rueckstellwert mitziehen. Rueckgaengig stellt es zurueck."""
        with self.schloss:
            if alt is None or neu is None or a.soll.get(p) != alt:
                return
            n, (art, k) = "%s %s" % (a.typ, a.ip), p.split("/")[:2]
            erste = self._merken(
                [(n, p)], "Änderung am Gerät %s %s" % (n, "EQ" if art.startswith("eq") else p)
            )
            if art == "gain":
                c = "%s/%s" % (n, k)
                for g in self.gruppen.values():
                    if c in g["basis"]:
                        g["basis"][c] += neu - alt
            with a.schloss:
                a.soll[p], a.bestaetigt[p] = neu, neu
                if p in a.start and not art.startswith(
                    "eq"
                ):  # beim Beenden bleibt die Aenderung von Hand; unsere EQ-Baender werden geraeumt
                    lo, hi, _ = a.PARAM[art]
                    a.start[p] = min(hi, max(lo, a.start[p] + neu - alt)) if art == "gain" else neu
            if art.startswith("eq"):
                a.eq_fremd, was = True, "Eingangs-EQ geändert"
            else:
                was = (
                    "Pegel %.1f dB" % neu
                    if art == "gain"
                    else "Eingangs-EQ " + ("aus" if neu else "ein")
                    if art == "einaus"
                    else ("stumm" if neu else "offen")
                )
            ort = "Im Setup" if a.setup_live else "Am Gerät"
            wo = "Eingang" if a.typ == "CVR" and art.startswith(("eq", "einaus")) else "Kanal"
            a.fremd = (ort + " geändert: %s %d %s" % (wo, int(k) + 1, was), time.perf_counter())
            self.notiz(
                "%s %s %d %s geändert: %s"
                % (a.anzeige(), wo, int(k) + 1, ort[0].lower() + ort[1:], was),
                not erste,
            )

    def eq_orte(self, c):
        """Wo der Gruppen-EQ fuer diesen Ausgang hingehoert. CVR: Der Eingangs-EQ sitzt VOR der Matrix (am Geraet gemessen,
        REVIEW R-76), also in die Eingaenge, die den Ausgang speisen. IPD: eigener Kanal."""
        a, k = self.amp(c)
        if not a:
            return []
        n = "%s %s" % (a.typ, a.ip)
        if a.typ != "CVR":
            return [(n, k)]
        weg = a.mess.get("weg") or []
        return [(n, x[0]) for x in weg[k]["q"]] if k < len(weg) else []

    def verbunden(self, name, gruppen=None):
        """Gruppen, die sich mit dieser einen Eingang teilen (auch ueber Ecken). Sie haben zwangslaeufig denselben EQ."""
        gr = gruppen or self.gruppen
        orte = {n: {o for c in g["kanaele"] for o in self.eq_orte(c)} for n, g in gr.items()}
        dabei, neu = {name}, True
        while neu:
            neu = [n for n in gr if n not in dabei and any(orte[n] & orte[m] for m in dabei)]
            dabei.update(neu)
        return [n for n in gr if n in dabei]

    @staticmethod
    def _eq_kopieren(von, nach):
        for f in ("A", "B", "seite", "ein", "eq_benutzt"):
            nach[f] = copy.deepcopy(von[f])

    def _angleichen(self, gr):
        """Nach neuer Einteilung oder neuem Preset: Gruppen am selben Eingang bekommen den EQ der ersten, die einen benutzt."""
        fertig = set()
        for n in gr:
            if n in fertig:
                continue
            teil = self.verbunden(n, gr)
            fertig.update(teil)
            von = next((gr[m] for m in teil if gr[m]["eq_benutzt"]), None)
            for m in teil if von else ():
                if gr[m] is not von:
                    self._eq_kopieren(von, gr[m])

    def _eq_werte(self, g):
        w, baender = (
            {},
            g[g["seite"]]
            if g["ein"]
            else [dict(FLACH, hz=b["hz"], q=b["q"]) for b in g[g["seite"]]],
        )
        for n, k in dict.fromkeys(o for c in g["kanaele"] for o in self.eq_orte(c)):
            a = self.amps[n]
            a.eq_fremd = False
            for i, b in enumerate(baender):
                if "eqdb/%d/%d" % (k, i) not in a.ist:
                    continue
                if b["db"] == 0 and "eqdb/%d/%d" % (k, i) not in a.soll:
                    continue  # unbenutzte Baender nicht anfassen
                for p, x in (
                    ("eqhz", b["hz"]),
                    ("eqq", b["q"]),
                    ("eqdb", b["db"]),
                    ("eqtyp", 128 if a.typ == "IPD" else 0),
                    ("eqein", 1),
                ):
                    if p != "eqein" or a.typ == "IPD":
                        w[(n, "%s/%d/%d" % (p, k, i))] = x
        return w

    def eq(self, name, d):
        """d: {"band": i, "hz":, "db":, "q":} oder {"seite": "A"|"B"} oder {"ein": bool} oder {"kopie": True} oder {"flach": True}"""
        with self.schloss:
            g = self.gruppen[name]
            vor = copy.deepcopy(self.gruppen)
            if "band" in d:
                b = g[g["seite"]][self._index(d["band"])]
                for k, lo, hi, st in (("hz", 20, 20000, 0), ("db", -12, 12, 1), ("q", 0.4, 25, 1)):
                    if k in d:
                        b[k] = round(min(hi, max(lo, self._zahl(d[k]))), st)
                text = "EQ %s Band %d: %g Hz, %+.1f dB, Q %g" % (
                    g["seite"],
                    int(d["band"]) + 1,
                    b["hz"],
                    b["db"],
                    b["q"],
                )
            elif d.get("seite") in ("A", "B"):
                g["seite"] = d["seite"]
                text = "EQ auf Seite %s" % d["seite"]
            elif "ein" in d:
                g["ein"] = bool(d["ein"])
                text = "EQ " + ("ein" if g["ein"] else "aus")
            elif d.get("kopie"):
                andere = "B" if g["seite"] == "A" else "A"
                g[andere] = copy.deepcopy(g[g["seite"]])
                text = "EQ Seite %s nach %s kopiert" % (g["seite"], andere)
            elif d.get("flach"):
                g[g["seite"]] = [dict(FLACH, hz=h) for h in (100, 400, 1600, 6400)]
                text = "EQ Seite %s auf flach" % g["seite"]
            else:
                return "unbekannte EQ-Aktion"
            g["eq_benutzt"] = True
            w = self._eq_werte(g)
            for n in self.verbunden(name):
                if n != name:
                    self._eq_kopieren(g, self.gruppen[n])
                    w.update(self._eq_werte(self.gruppen[n]))
            nach, self.gruppen = self.gruppen, vor  # Merken braucht den Stand davor
            neu = self._merken(w, "eq %s %s" % (name, d.get("band", sorted(d)[0])))
            self.gruppen = nach
            f = self._soll(w)
            self.notiz("%s: %s" % (name, text), not neu and "band" in d)
        return "; ".join(f) or None

    def eingang_ein(self, name):
        """Umgangene Eingangs-EQ der Gruppe einschalten (nur CVR), sonst wirkt der Gruppen-EQ dort nicht."""
        with self.schloss:
            w = {
                (n, "einaus/%d" % k): 0
                for c in self.gruppen[name]["kanaele"]
                for n, k in self.eq_orte(c)
                if self.amps[n].ist.get("einaus/%d" % k)
            }
            if not w:
                return "Der Eingangs-EQ ist hier schon eingeschaltet"
            self._merken(w, "eingang ein %.3f" % time.monotonic())
            f = self._soll(w)
            self.notiz("%s: Eingangs-EQ eingeschaltet (%d Eingänge)" % (name, len(w)))
        return "; ".join(f) or None

    @staticmethod
    def _zahl(x):
        x = float(x)
        if x != x or x in (float("inf"), float("-inf")):
            raise ValueError("keine Zahl")
        return x

    @staticmethod
    def _index(i):
        i = int(i)
        if not 0 <= i < BAENDER:
            raise ValueError("Band gibt es nicht")
        return i

    def gain(self, name, offset):
        with self.schloss:
            return self._pegel(
                name,
                round(min(20, max(-60, self._zahl(offset))), 1),
                self.gruppen[name].get("balance", 0.0),
                "Gruppenpegel",
            )

    def _pegel(self, name, offset, balance, was):
        with self.schloss:
            g = self.gruppen[name]
            ziel = dict(g, gain=offset, balance=balance)
            w, grenze = {}, []
            basis = dict(g["basis"])
            for c in g["kanaele"]:
                a, k = self.amp(c)
                p = "gain/%d" % k
                if not a or p not in a.ist:
                    continue
                basis.setdefault(c, a.soll.get(p, a.ist[p]) - self.versatz(g, c))
                v = self.versatz(ziel, c)
                lo, hi, _ = a.PARAM["gain"]
                if not lo <= basis[c] + v <= hi:
                    grenze.append(a.anzeige())
                w[("%s %s" % (a.typ, a.ip), p)] = basis[c] + v
            if grenze and offset > g["gain"]:
                return (
                    "Gruppe bleibt bei %+.1f dB: %s ist am Anschlag, sonst verschiebt sich die Balance"
                    % (g["gain"], ", ".join(sorted(set(grenze))))
                )
            neu = self._merken(w, was + " " + name)
            g["gain"], g["balance"], g["basis"] = offset, balance, basis
            f = self._soll(w)
            self.notiz(
                "%s: %s %+.1f dB" % (name, was, balance if was == "Top/Sub" else offset), not neu
            )
        return "; ".join(f) or None

    def mute(self, name, an):
        with self.schloss:
            w = {}
            for c in self.gruppen[name]["kanaele"]:
                a, k = self.amp(c)
                if a and "mute/%d" % k in a.ist:
                    w[("%s %s" % (a.typ, a.ip), "mute/%d" % k)] = 1 if an else 0
            self._merken(w, "mute %s %s" % (name, time.monotonic()))
            self._von_hand(w)
            f = self._soll(w)
            self.notiz("%s: %s" % (name, "stumm" if an else "offen"))
        return "; ".join(f) or None

    def undo(self, vor=False):
        with self.schloss:
            von, nach = (
                (self.vor_liste, self.zurueck_liste)
                if vor
                else (self.zurueck_liste, self.vor_liste)
            )
            if not von:
                return "nichts zum " + ("Wiederholen" if vor else "Zurücknehmen")
            e = von.pop()
            jetzt = {
                (n, p): self.amps[n].soll.get(p, self.amps[n].ist.get(p))
                for n, p in e["werte"]
                if n in self.amps
            }
            nach.append(
                {
                    "art": e["art"],
                    "t": 0,
                    "werte": {k: w for k, w in jetzt.items() if w is not None},
                    "gruppen": copy.deepcopy(self.gruppen),
                    "offen": copy.copy(self.offen_vorher),
                }
            )
            self.offen_vorher = e["offen"]
            self.gruppen = e["gruppen"]
            f = self._soll({k: w for k, w in e["werte"].items() if k[1] in self.amps[k[0]].ist})
            self._gruppen_speichern()
            self.notiz(
                ("Wiederholt: " if vor else "Zurückgenommen: ")
                + re.sub(r" \d+\.\d+$", "", e["art"])
            )
        return "; ".join(f) or None

    # ---- Gruppen ----
    def _gruppen_speichern(self):
        with open(self.pfad_gruppen, "w", encoding="utf-8") as f:
            json.dump(
                {n: g["kanaele"] for n, g in self.gruppen.items()}, f, ensure_ascii=False, indent=1
            )

    def gruppen_setzen(self, neu):
        """neu: {Name: [Kanalkennungen]}. Kanaele, die eine Gruppe verlassen, verlieren deren EQ und Pegelversatz."""
        if not isinstance(neu, dict) or not 1 <= len(neu) <= 12:
            return "1 bis 12 Gruppen"
        alle, da = [c for a in self.amps for c in self.kanaele(a)], set()
        for n, ks in neu.items():
            if not re.fullmatch(r"[^<>&\"]{1,24}", n) or not isinstance(ks, list):
                return "Gruppenname ungültig"
            for c in ks:
                if c in da:
                    return "%s steckt in zwei Gruppen" % c
                da.add(c)
        with self.schloss:
            alt = self.gruppen
            wo = {c: n for n, g in alt.items() for c in g["kanaele"]}
            g2 = {n: copy.deepcopy(alt[n]) if n in alt else self.neue([]) for n in neu}
            werte = {}
            for n, ks in neu.items():
                bekannt = [
                    c for c in alt.get(n, {}).get("kanaele", []) if c not in alle
                ]  # gerade nicht verbundene Amps behalten
                g2[n]["kanaele"] = [c for c in ks if c in alle] + [
                    c for c in bekannt if c not in ks
                ]
                g2[n]["basis"] = {c: b for c, b in g2[n]["basis"].items() if c in ks}
            for c in alle:
                ziel = next((n for n, ks in neu.items() if c in ks), None)
                if wo.get(c) != ziel:
                    a, k = self.amp(c)
                    n = "%s %s" % (a.typ, a.ip)
                    orte = (
                        {q for _, q in self.eq_orte(c)} if wo.get(c) else set()
                    )  # vorher ohne Gruppe: da war kein Gruppen-EQ
                    for p, w in list(a.start.items()):
                        if p.startswith("eq") and int(p.split("/")[1]) in orte:
                            werte[(n, p)] = w
                    if wo.get(c) and c in alt[wo[c]]["basis"]:
                        werte[(n, "gain/%d" % k)] = alt[wo[c]]["basis"][c]
                    if ziel and (g2[ziel]["gain"] or g2[ziel].get("balance")):
                        b = werte.get(
                            (n, "gain/%d" % k), a.soll.get("gain/%d" % k, a.ist.get("gain/%d" % k))
                        )
                        if b is not None:
                            g2[ziel]["basis"][c] = b
                            werte[(n, "gain/%d" % k)] = b + self.versatz(g2[ziel], c)
            self._angleichen(g2)
            for g in g2.values():
                if g["eq_benutzt"]:
                    werte.update(self._eq_werte(g))
            self._merken(
                werte, "Gruppen %s" % time.monotonic()
            )  # erst jetzt sind alle Werte bekannt
            self.gruppen = g2
            f = self._soll(werte)
            self._gruppen_speichern()
            self.notiz(
                "Gruppen: " + ", ".join("%s (%d)" % (n, len(g["kanaele"])) for n, g in g2.items())
            )
        return "; ".join(f) or None

    def preset_gewechselt(self, a):
        """Neues Preset im Amp: alte Soll- und Startwerte gelten nicht mehr, nichts wird automatisch gesendet."""
        with self.schloss:
            n = "%s %s" % (a.typ, a.ip)
            for g in self.gruppen.values():
                g["basis"] = {c: b for c, b in g["basis"].items() if not c.startswith(n + "/")}
            for l in (self.zurueck_liste, self.vor_liste):
                for e in l:
                    e["werte"] = {k: w for k, w in e["werte"].items() if k[0] != n}
                    for g in e["gruppen"].values():
                        g["basis"] = {
                            c: b for c, b in g["basis"].items() if not c.startswith(n + "/")
                        }
            self.notiz("%s: anderes Preset geladen (%s)" % (a.anzeige(), a.preset))

    def nachsenden(self):
        """Gruppen-EQ noch einmal auf alle Kanaele (z. B. nach Presetwechsel)."""
        with self.schloss:
            w = {}
            self._angleichen(self.gruppen)
            for g in self.gruppen.values():
                if g["eq_benutzt"]:
                    w.update(self._eq_werte(g))
            for a in self.amps.values():
                a.eq_neu = False
            f = self._soll(w)
            self.notiz("Gruppen-EQ neu gesendet")
        return "; ".join(f) or None

    def alles_zurueck(self):
        with self.schloss:
            self._merken(
                [(n, p) for n, a in self.amps.items() for p in a.start],
                "Alles zurückstellen %s" % time.monotonic(),
            )
            for a in self.amps.values():
                a.zurueck()
            self.gruppen = {n: self.neue(g["kanaele"]) for n, g in self.gruppen.items()}
            self.notiz("Alles auf den Stand vom Programmstart")

    # ---- Staende ----
    def stand_speichern(self, name):
        n = re.sub(r"[^A-Za-z0-9ÄÖÜäöüß ._-]", "_", str(name)).strip(" .")[:40]
        if not n:
            return "Name fehlt"
        os.makedirs(self.pfad_staende, exist_ok=True)
        with self.schloss:
            pfad = os.path.join(self.pfad_staende, n + ".json")
            if os.path.exists(pfad):
                return "Diesen Namen gibt es schon"
            d = {
                "zeit": time.strftime("%Y-%m-%d %H:%M"),
                "gruppen": self.gruppen,
                "amps": {
                    k: {
                        "preset": a.preset,
                        "werte": {p: w for p, w in a.ist.items()},
                        "physisch": a.band_karte(),
                    }
                    for k, a in self.amps.items()
                },
            }
            with open(pfad, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
            self.notiz("Stand gespeichert: " + n)
        return None

    def staende(self):
        try:
            return sorted(x[:-5] for x in os.listdir(self.pfad_staende) if x.endswith(".json"))
        except OSError:
            return []

    def _stand(self, name):
        if name not in self.staende():
            raise ValueError("Stand nicht gefunden")
        with open(os.path.join(self.pfad_staende, name + ".json"), encoding="utf-8") as f:
            return json.load(f)

    def stand_vergleich(self, name):
        d, zeilen, w = self._stand(name), [], {}
        for n, x in d["amps"].items():
            a = self.amps.get(n)
            if not a:
                zeilen.append("%s ist nicht verbunden" % n)
                continue
            if ohne_m(a.preset) != ohne_m(x["preset"]) or a.band_karte() != x["physisch"]:
                zeilen.append(
                    "%s: Preset war %s, jetzt %s. Wird ausgelassen"
                    % (a.anzeige(), x["preset"], a.preset)
                )
                continue
            for p, soll in x["werte"].items():
                if p in a.ist and not a.gleich(p, a.ist[p], soll):
                    zeilen.append(
                        "%s %s: %g → %g" % (a.anzeige(), p, round(a.ist[p], 2), round(soll, 2))
                    )
                    w[(n, p)] = soll
        return zeilen, w, d

    def stand_laden(self, name):
        with self.schloss:
            zeilen, w, d = self.stand_vergleich(name)
            self._merken(w, "Stand %s" % name)
            self.gruppen = d["gruppen"]
            f = self._soll(w)
            self._gruppen_speichern()
            self.notiz("Stand geladen: %s (%d Werte)" % (name, len(w)))
        return "; ".join(f) or None

    def stand(self):
        with self.schloss:
            return {
                "gruppen": copy.deepcopy(self.gruppen),
                "log": self.log[-30:],
                "zurueck": len(self.zurueck_liste),
                "vor": len(self.vor_liste),
                "staende": self.staende(),
                "sperre": self.sperre,
                "alles_stumm": self.offen_vorher is not None,
            }
