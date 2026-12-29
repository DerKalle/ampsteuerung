# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
from lauf import *

a, b, Z = start()
try:
    C1, C2, I1, I2 = "CVR 127.0.0.1", "CVR 127.0.0.2", "IPD 127.0.0.3", "IPD 127.0.0.4"
    t(
        "vier Amps da",
        warte(lambda: len(st()["amps"]) == 4 and fertig(), 25),
        [(x["id"], x["fehler"], len(x["ist"])) for x in st()["amps"]],
    )
    t(
        "Namen",
        warte(
            lambda: (
                [x["name"] for x in st()["amps"]]
                == ["CVR Rack links", "CVR Rack rechts", "IPD Delay", "IPD Monitore"]
            )
        ),
        [x["name"] for x in st()["amps"]],
    )
    s = st()
    print("  Rate", [(x["id"], x["rate"]) for x in s["amps"]], "sub", [x["sub"] for x in s["amps"]])
    t("alle in Gruppe Alle", len(s["regie"]["gruppen"]["Alle"]["kanaele"]) == 12)
    g0 = dict(amp(C1)["ist"])
    t(
        "Gruppenpegel",
        post("/gruppe/gain", gruppe="Alle", wert=-3).get("ok")
        and warte(fertig)
        and abs(amp(C1)["ist"]["gain/0"] - g0["gain/0"] + 3) < 0.01,
    )
    r = post("/gruppe/balance", gruppe="Alle", wert=-4)
    warte(fertig)
    x = amp(C1)
    sub = x["sub"]
    t(
        "Top/Sub -4: nur Subs leiser",
        r.get("ok")
        and all(
            abs(x["ist"]["gain/%d" % k] - g0["gain/%d" % k] + 3 + (4 if sub[k] else 0)) < 0.01
            for k in range(4)
        ),
        (r, sub, x["ist"], g0),
    )
    time.sleep(1.6)
    r = post("/gruppe/balance", gruppe="Alle", wert=5)
    warte(fertig)
    x = amp(C1)
    t(
        "Top/Sub +5: nur Tops leiser",
        all(
            abs(x["ist"]["gain/%d" % k] - g0["gain/%d" % k] + 3 + (0 if sub[k] else 5)) < 0.01
            for k in range(4)
        ),
        x["ist"],
    )
    post("/undo")
    t(
        "Undo",
        warte(
            lambda: (
                abs(amp(C1)["ist"]["gain/0"] - g0["gain/0"] + 3 + (4 if sub[0] else 0)) < 0.01
                and fertig()
            )
        )
        and st()["regie"]["gruppen"]["Alle"]["balance"] == -4,
    )
    post("/gruppe/balance", gruppe="Alle", wert=0)
    post("/gruppe/gain", gruppe="Alle", wert=0)
    warte(fertig)
    t(
        "wieder Ausgang",
        all(abs(amp(C1)["ist"][p] - g0[p]) < 0.01 for p in g0 if p.startswith("gain")),
    )
    m0 = [{p: w for p, w in x["ist"].items() if p.startswith("mute")} for x in st()["amps"]]
    post("/setzen", amp=C1, p="mute/3", wert=1)
    warte(fertig)
    post("/alles/stumm", an=True)
    t(
        "alles stumm",
        warte(
            lambda: (
                fertig()
                and all(
                    x["ist"]["mute/%d" % k] == 1 for x in st()["amps"] for k in range(x["kanaele"])
                )
            )
        ),
    )
    post("/alles/stumm", an=False)
    t(
        "zurueck, vorher Stummes bleibt stumm",
        warte(fertig)
        and amp(C1)["ist"]["mute/3"] == 1
        and amp(C1)["ist"]["mute/0"] == m0[0]["mute/0"],
    )
    post("/setzen", amp=C1, p="mute/3", wert=0)
    warte(fertig)
    post("/alles/stumm", an=True)
    warte(fertig)
    post("/undo")
    warte(fertig)
    t(
        "Undo nimmt Alles stumm ganz zurueck",
        not st()["regie"]["alles_stumm"] and amp(C1)["ist"]["mute/0"] == 0,
    )
    post("/alles/stumm", an=True)
    warte(fertig)
    post("/setzen", amp=C1, p="mute/0", wert=0)
    warte(fertig)
    post("/setzen", amp=C1, p="mute/0", wert=1)
    warte(fertig)
    post("/alles/stumm", an=False)
    warte(fertig)
    t(
        "von Hand stumm bleibt stumm",
        amp(C1)["ist"]["mute/0"] == 1 and amp(C1)["ist"]["mute/1"] == 0,
        amp(C1)["ist"],
    )
    post("/setzen", amp=C1, p="mute/0", wert=0)
    warte(fertig)
    post("/gruppe/eq", gruppe="Alle", band=0, hz=250, db=-6, q=2)
    t("Gruppen-EQ", warte(fertig) and amp(C2)["ist"]["eqdb/0/0"] == -6, amp(C2)["ist"])
    # Setup-Auftraege bei laufender Beobachtung
    n = [0, 0]
    import threading

    halt = threading.Event()
    luecke = [0]

    def zaehl():
        while not halt.is_set():
            luecke[0] = max(luecke[0], amp(C2)["alter_ms"] or 0)
            time.sleep(0.03)

    th = threading.Thread(target=zaehl)
    th.start()
    r = auftrag("/amp/lesen", amp="CVR", ip="127.0.0.1")
    p = r.get("ergebnis", {}).get("preset")
    t("CVR lesen", p and p["amp"] == "CVR", r)
    r = auftrag("/amp/lesen", amp="IPD", ip="127.0.0.3")
    q = r.get("ergebnis", {}).get("preset")
    t("IPD lesen bei laufender Beobachtung", q and q["amp"] == "IPD", r)
    t("IPD danach wieder beobachtet", warte(fertig))
    r = auftrag("/amp/namen", amp="CVR", ip="127.0.0.1")
    t("Plaetze CVR", len(r.get("ergebnis", {}).get("namen", [])) == 40, r)
    r = auftrag("/amp/namen", amp="IPD", ip="127.0.0.3")
    t("Plaetze IPD", len(r.get("ergebnis", {}).get("namen", [])) == 100, r)
    t(
        "Lesen laesst Gruppen-EQ in Ruhe",
        warte(fertig)
        and not any(x["eq_neu"] for x in st()["amps"])
        and amp(I1)["ist"].get("eqdb/0/0") == -6,
        amp(I1),
    )
    p["kanaele"][0]["delay"] = 3.21
    r = auftrag("/amp/senden", amp="CVR", ip="127.0.0.1", preset=p, mute="stumm")
    t("Preset uebertragen", not r.get("fehler") and r["ergebnis"]["geschrieben"] > 0, r)
    t("Name nach Uebertragen", warte(lambda: "vom PC" in amp(C1)["preset"]), amp(C1)["preset"])
    t(
        "danach stumm und bleibt stumm",
        warte(fertig) and [amp(C1)["ist"]["mute/%d" % k] for k in range(4)] == [1] * 4,
        amp(C1)["ist"],
    )
    time.sleep(2)
    t(".. auch nach 2 s", [amp(C1)["ist"]["mute/%d" % k] for k in range(4)] == [1] * 4)
    q["kanaele"][0]["delay"] = 2
    r = auftrag("/amp/senden", amp="IPD", ip="127.0.0.3", preset=q, mute="stumm")
    t("IPD uebertragen", not r.get("fehler"), r)
    t("IPD: Name nach Uebertragen", warte(lambda: "vom PC" in amp(I1)["preset"]), amp(I1)["preset"])
    t(
        "IPD bleibt stumm",
        warte(fertig) and [amp(I1)["ist"]["mute/%d" % k] for k in range(2)] == [1, 1],
        amp(I1),
    )
    r = auftrag("/amp/speichern", amp="CVR", ip="127.0.0.1", preset=p, platz=7, name="Neu7")
    t("Platz speichern", not r.get("fehler"), r)
    for typ, ip, i in (("CVR", "127.0.0.1", C1), ("IPD", "127.0.0.3", I1)):
        r = auftrag("/amp/strom", amp=typ, ip=ip, an=False)
        t(typ + " Standby", not r.get("fehler") and warte(lambda: amp(i)["standby"]), r)
        r = auftrag("/amp/strom", amp=typ, ip=ip, an=True)
        t(
            typ + " ein, stumm",
            not r.get("fehler")
            and warte(lambda: not amp(i)["standby"] and amp(i)["ist"].get("mute/0") == 1),
            (r, amp(i)),
        )
        time.sleep(3)
        t(
            typ + " oeffnet nicht von selbst",
            amp(i)["ist"].get("mute/0") == 1 and amp(i)["ist"].get("mute/1") == 1,
        )
    r = auftrag("/amp/geraet", amp="IPD", ip="127.0.0.4", name="Moni 2")
    t(
        "Name aendern",
        not r.get("fehler") and warte(lambda: amp(I2)["name"] == "Moni 2"),
        (r, amp(I2)["name"]),
    )
    r = auftrag("/amp/sichern", amp="CVR", ip="127.0.0.1")
    t("ganz sichern", not r.get("fehler") and not r["ergebnis"]["fehler"], r)
    halt.set()
    th.join()
    t("andere CVR lief dabei weiter (groesste Luecke %d ms)" % luecke[0], luecke[0] < 900)
    # Live im Setup
    r = post("/live/start", ip="127.0.0.2")
    d = r.get("doc")
    t("Setup live", d, r)
    d["kanaele"][1]["eq"][0].update(an=True, typ="Glocke", hz=1000, db=-3, q=1)
    r2 = post("/live/setzen", preset=d, nr=r["nr"])
    t("Setup live schreibt", r2.get("nr"), r2)
    t("Beobachtung laeuft mit", amp(C2)["alter_ms"] < 500)
    r = auftrag("/amp/lesen", amp="CVR", ip="127.0.0.2")
    t("Auftrag an Live-Amp abgelehnt", "live" in r.get("fehler", ""), r)
    r = auftrag("/amp/lesen", amp="CVR", ip="127.0.0.1")
    t("an anderem Amp erlaubt", not r.get("fehler"), r)
    post("/live/ende")
    t("entfernen verweigert", "da" in post("/anlage/weg", amp=C2).get("fehler", ""))
    t("falscher Wert", post("/setzen", amp=C2, p="eqdb/0/0", wert=1).get("fehler"))
    t("Datei nur csv", urllib.request.urlopen(U + "/dateien").status == 200)
    try:
        urllib.request.urlopen(U + "/datei/..%2Fanlage.json")
        t("Pfad gesperrt", 0)
    except urllib.error.HTTPError as e:
        t("Pfad gesperrt", e.code == 404)
    c = prog(Z)
    t("zweiter Start endet sofort", c.wait(8) == 0)
    time.sleep(6)
    v = get("/verlauf?amp=CVR%20127.0.0.2")["punkte"]
    t("Verlauf", len(v) > 5 and v[-1]["dauer"], v[-1:])
    # Sim weg
    r = post("/passwort", neu="test1234")
    t("gesperrt ohne Anmeldung", "fehler" in post("/setzen", amp=C2, p="mute/0", wert=1))
    os.remove(Z + "/daten/zugang.json")
    b.terminate()
    t("Ende von aussen", b.wait(15) == 0)
    b = prog(Z, False)
    t("merkt sich die Anlage", warte(lambda: len(st()["amps"]) == 4 and fertig(), 25))
    post("/gruppe/gain", gruppe="Alle", wert=-5)
    warte(fertig)
    g = amp(C2)["ist"]["gain/0"]
    r = post("/ende", zurueck=True)
    t("Ende mit Zurueckstellen", r.get("ok") and not r["offen"] and b.wait(15) == 0, r)
    b = prog(Z, False)
    warte(lambda: fertig() and len(st()["amps"]) == 4, 25)
    t("zurueckgestellt", abs(amp(C2)["ist"]["gain/0"] - g - 5) < 0.01)
    a.kill()
    a.wait()
    t(
        "Ausfall gemeldet",
        warte(lambda: all(x["fehler"] for x in st()["amps"]), 25),
        [x["fehler"] for x in st()["amps"]],
    )
    time.sleep(6)
    t("fehlenden entfernen", post("/anlage/weg", amp=C2).get("ok") and len(st()["amps"]) == 3)
    t0 = time.time()
    post("/ende")
    t("Ende trotz fehlender Amps %.1f s" % (time.time() - t0), b.wait(20) == 0)
    print(os.listdir(Z + "/daten"))
    print(
        open([Z + "/daten/" + f for f in os.listdir(Z + "/daten") if "messwerte" in f][0]).read()[
            :500
        ]
    )
finally:
    a.kill()
    b.kill()
    print(open("/tmp/zsim.log").read()[-300:])
    print(open("/tmp/zprog.log").read()[-1500:])
    print("GESAMT", gut)
