# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
# Kalles Testrunde vom 28.12.: Einschalten mit altem Stand, Last frei, Aenderungsliste, Nachfrage ab 6 dB, Preset laden, Eingangs-EQ in der Kurve
from lauf import *
from playwright.sync_api import sync_playwright

C = "CVR 127.0.0.1"
I = "IPD 127.0.0.3"
m = lambda i: [amp(i)["ist"].get("mute/%d" % k) for k in range(amp(i)["kanaele"])]
srv, sim, Z = start()
err = []


def strom(typ, ip, an):
    return auftrag("/amp/strom", amp=typ, ip=ip, an=an)


try:
    warte(fertig, 25)
    for i, typ, ip in ((C, "CVR", "127.0.0.1"), (I, "IPD", "127.0.0.3")):
        n = amp(i)["kanaele"]
        soll = [k % 2 for k in range(n)]
        for k in range(n):
            post("/setzen", amp=i, p="mute/%d" % k, wert=soll[k])
        t(typ + " Ausgangslage", warte(lambda: m(i) == soll))
        strom(typ, ip, False)
        t(
            typ + " Standby zeigt, was aufgeht",
            warte(
                lambda: (
                    amp(i)["standby"]
                    and amp(i)["oeffnet"] == [k + 1 for k in range(n) if not soll[k]]
                ),
                20,
            ),
            amp(i)["oeffnet"],
        )
        r = strom(typ, ip, True)
        t(
            typ + " an: Stand von vorher",
            warte(lambda: not amp(i)["standby"] and m(i) == soll, 40),
            (m(i), r),
        )
        strom(typ, ip, False)
        warte(lambda: amp(i)["standby"], 20)
        post("/alles/stumm", an=True)
        strom(typ, ip, True)
        time.sleep(3)
        t(
            typ + " Alles stumm im Standby gewinnt",
            warte(lambda: not amp(i)["standby"] and m(i) == [1] * n, 40),
            m(i),
        )
    post("/setzen", amp=I, p="mute/0", wert=0)
    warte(lambda: m(I)[0] == 0)
    strom("IPD", "127.0.0.3", False)
    warte(lambda: amp(I)["standby"], 20)
    post("/power", amp=I, an=True)
    t(
        "IPD ueber die Uebersicht geweckt",
        warte(lambda: not amp(I)["standby"] and m(I) == [0, 1], 60),
        m(I),
    )
    with sync_playwright() as p:
        B = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        g = B.new_page(viewport={"width": 1400, "height": 950})
        g.on("pageerror", lambda e: err.append(str(e)))
        dl = []
        wahl = [True]
        g.on("dialog", lambda d: (dl.append(d.message), d.accept() if wahl[0] else d.dismiss()))
        g.goto(U + "/#amp/" + C)
        g.wait_for_selector(".channel-grid input[inputmode=decimal]")
        s = g.locator(".channel-grid input[inputmode=decimal]").first
        s.fill("5")
        s.press("Enter")
        g.wait_for_timeout(700)
        t(
            "Last 5 Ohm",
            s.input_value() == "5" and '"' in g.evaluate("localStorage.getItem('ohm')"),
            g.evaluate("localStorage.getItem('ohm')"),
        )
        s.fill("0")
        s.press("Enter")
        g.wait_for_timeout(300)
        t("Last 0 abgelehnt", s.input_value() == "5")
        g.click("text=Im Setup bearbeiten")
        f = g.frame_locator("#setup")
        f.locator('#dialog button:has-text("Live an der Anlage")').click()
        f.locator("#live").wait_for()
        g.wait_for_timeout(800)
        F = g.frame(url="**/setup*") or [x for x in g.frames if "setup" in x.url][0]
        t(
            "Live zeigt Preset",
            "Preset „" in f.locator("#livet").inner_text(),
            f.locator("#livet").inner_text(),
        )
        t("keine Aenderung am Anfang", f.locator("#herkunft").is_hidden())
        q = f.locator("#f_trim")
        v = float(q.input_value().replace(",", "."))
        q.fill(str(v - 9).replace(".", ","))
        q.press("Tab")
        g.wait_for_timeout(1200)
        t("leiser ohne Frage", not dl, dl)
        t(
            "1 Aenderung",
            f.locator("#herkunft").inner_text() == "1 Änderung",
            f.locator("#herkunft").inner_text(),
        )
        f.locator("#herkunft").click()
        t("Liste", "Trim" in f.locator("#dialog").inner_text(), f.locator("#dialog").inner_text())
        g.screenshot(path="/tmp/n1.png")
        f.locator('#dialog button:has-text("Schließen")').click()
        wahl[0] = False
        q = f.locator("#f_trim")
        q.fill(str(v).replace(".", ","))
        q.press("Tab")
        g.wait_for_timeout(1500)
        t(
            "+9 dB fragt nach, Nein laesst alles",
            len(dl) == 1 and "9 dB lauter" in dl[0] and F.evaluate("D.kanaele[0].trim") == v - 9,
            (dl, F.evaluate("D.kanaele[0].trim")),
        )
        wahl[0] = True
        q = f.locator("#f_trim")
        q.fill(str(v).replace(".", ","))
        q.press("Tab")
        g.wait_for_timeout(1500)
        t(
            "+9 dB mit Ja",
            len(dl) == 2
            and F.evaluate("D.kanaele[0].trim") == v
            and f.locator("#herkunft").is_hidden(),
            (dl[1:], F.evaluate("D.kanaele[0].trim")),
        )
        f.locator("#lend").click()
        g.wait_for_timeout(400)
        dl.clear()
        t("nach Live nichts ungespeichert", f.locator("#park").is_hidden() and not dl, dl)
        F.evaluate("aendern('trim',-3);zeichne()")
        nm = F.evaluate("D.name")
        F.evaluate("neuDok(kl(D))")
        t(
            "Ungespeichertes geparkt statt gefragt",
            not dl and nm in f.locator("#park").inner_text(),
            dl,
        )
        f.locator("#park").click()
        t("geparkt zurueckgeholt", F.evaluate("offen()") and f.locator("#park").is_hidden())
        k = f.locator('#amps button:has-text("Preset laden")').first
        F.evaluate("gesp=JSON.stringify(D)")
        k.click()
        f.locator('#dialog button:has-text("Alt5")').wait_for(timeout=15000)
        t(
            "Preset laden",
            "Jetzt geladen" in f.locator("#dialog").inner_text(),
            f.locator("#dialog").inner_text()[:200],
        )
        g.screenshot(path="/tmp/n2.png")
        f.locator('#dialog button:has-text("Schließen")').click()
        f.locator('#amps button[title^="Aktuellen Stand"]').nth(1).click()
        g.wait_for_timeout(2500)
        t("Klick auf Amp zeigt seinen Stand", F.evaluate("ziel") == "127.0.0.2")
        tx = f.locator("#amps").inner_text()
        t(
            "Beschriftungen",
            "Einstellungen …" in tx
            and "Stand holen" not in tx
            and "Plätze" not in tx
            and "Gerät" not in tx,
        )
        # Kurve
        F.evaluate(
            """()=>{const k=D.kanaele;k.forEach((x,i)=>{x.ein.aus=false;x.ein.eq.forEach(b=>b.an=false);x.mix.forEach((m,q)=>{m.an=q===0;m.db=0})});K=0;akustik=false;seite='a';zeichne()}"""
        )
        t("ohne Eingangs-EQ keine Linie", f.locator(".mitein").count() == 0)
        F.evaluate(
            "()=>{Object.assign(D.kanaele[0].ein.eq[0],{an:true,typ:'Glocke',hz:1000,db:-6,q:1});K=2;zeichne()}"
        )
        t("Linie folgt der Matrix", f.locator(".mitein").count() == 1)
        x = F.evaluate("20*Math.log10(Math.hypot(...vorEq(D,2,1000)))")
        t("voller Anteil -6 dB", abs(x + 6) < 0.05, x)
        F.evaluate("()=>{Object.assign(D.kanaele[2].mix[1],{an:true,db:0});zeichne()}")
        x = F.evaluate("20*Math.log10(Math.hypot(...vorEq(D,2,1000)))")
        t("halber Anteil", abs(x + 2.5) < 0.1, x)
        x = F.evaluate("matrix(D,2)")
        t("zwei Eingaenge +6 dB", abs(x - 6.02) < 0.01, x)
        g.screenshot(path="/tmp/n3.png")
        F.evaluate("()=>{D.kanaele[2].mix[1].an=false;D.kanaele[2].mix[0].db=-6;zeichne()}")
        t(
            "Mixer -6 dB in der Kurve",
            abs(F.evaluate("ges(D,2)-pegel(D.kanaele[2],D.amp)") + 6) < 0.01,
        )
    t("keine Skriptfehler", not err, err)
finally:
    srv.kill()
    sim.kill()
    print("GESAMT", gut)
