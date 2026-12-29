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
            "Preset „" in f.locator("#live-title").inner_text(),
            f.locator("#live-title").inner_text(),
        )
        t("keine Aenderung am Anfang", f.locator("#changes").is_hidden())
        q = f.locator("#field-trim")
        v = float(q.input_value().replace(",", "."))
        q.fill(str(v - 9).replace(".", ","))
        q.press("Tab")
        g.wait_for_timeout(1200)
        t("leiser ohne Frage", not dl, dl)
        t(
            "1 Aenderung",
            f.locator("#changes").inner_text() == "1 Änderung",
            f.locator("#changes").inner_text(),
        )
        f.locator("#changes").click()
        t("Liste", "Trim" in f.locator("#dialog").inner_text(), f.locator("#dialog").inner_text())
        g.screenshot(path="/tmp/n1.png")
        f.locator('#dialog button:has-text("Schließen")').click()
        wahl[0] = False
        q = f.locator("#field-trim")
        q.fill(str(v).replace(".", ","))
        q.press("Tab")
        g.wait_for_timeout(1500)
        t(
            "+9 dB fragt nach, Nein laesst alles",
            len(dl) == 1
            and "9 dB lauter" in dl[0]
            and F.evaluate("setupPage.editor.preset.kanaele[0].trim") == v - 9,
            (dl, F.evaluate("setupPage.editor.preset.kanaele[0].trim")),
        )
        wahl[0] = True
        q = f.locator("#field-trim")
        q.fill(str(v).replace(".", ","))
        q.press("Tab")
        g.wait_for_timeout(1500)
        t(
            "+9 dB mit Ja",
            len(dl) == 2
            and F.evaluate("setupPage.editor.preset.kanaele[0].trim") == v
            and f.locator("#changes").is_hidden(),
            (dl[1:], F.evaluate("setupPage.editor.preset.kanaele[0].trim")),
        )
        amp_trim = "fetch('/live/doc',{method:'POST',headers:{'X-Amp':'1'},body:'{}'})"
        amp_trim += ".then((r) => r.json()).then((r) => r.doc.kanaele[0].trim)"
        q = f.locator("#field-trim")
        q.press("ArrowDown")
        q.press("ArrowDown")
        g.wait_for_timeout(1500)
        x = F.evaluate(amp_trim)
        t("Pfeiltaste geht live sofort in den Amp", x == v - 1, (x, v))
        q.press("ArrowUp")
        q.press("ArrowUp")
        g.wait_for_timeout(1500)
        x = F.evaluate(amp_trim)
        t("und zurueck", x == v, (x, v))
        f.locator("#live-end").click()
        g.wait_for_timeout(400)
        dl.clear()
        t("nach Live nichts ungespeichert", f.locator("#parked").is_hidden() and not dl, dl)
        F.evaluate("setupPage.changeValue('trim', -3); setupPage.redraw()")
        nm = F.evaluate("setupPage.editor.preset.name")
        F.evaluate("setupPage.openPreset(setupPage.copy(setupPage.editor.preset))")
        t(
            "Ungespeichertes geparkt statt gefragt",
            not dl and nm in f.locator("#parked").inner_text(),
            dl,
        )
        f.locator("#parked").click()
        t(
            "geparkt zurueckgeholt",
            F.evaluate("setupPage.hasUnsavedChanges()") and f.locator("#parked").is_hidden(),
        )
        k = f.locator('#amps button:has-text("Preset laden")').first
        F.evaluate("setupPage.markSaved()")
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
        t(
            "Klick auf Amp zeigt seinen Stand",
            "127.0.0.2" in f.locator("#amps button.active").inner_text(),
        )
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
            """() => {
              const { editor, redraw, selectChannel } = setupPage;
              for (const channel of editor.preset.kanaele) {
                channel.ein.aus = false;
                channel.ein.eq.forEach((band) => (band.an = false));
                channel.mix.forEach((source, i) => Object.assign(source, { an: i === 0, db: 0 }));
              }
              Object.assign(editor, { showAcoustic: false, side: "output" });
              selectChannel(0);
              redraw();
            }"""
        )
        t("ohne Eingangs-EQ keine Linie", f.locator(".with-input-eq").count() == 0)
        F.evaluate(
            """() => {
              const band = { an: true, typ: "Glocke", hz: 1000, db: -6, q: 1 };
              Object.assign(setupPage.editor.preset.kanaele[0].ein.eq[0], band);
              setupPage.selectChannel(2);
              setupPage.redraw();
            }"""
        )
        t("Linie folgt der Matrix", f.locator(".with-input-eq").count() == 1)

        def rechne(ausdruck):
            return F.evaluate(
                "async () => { const f = await import('/ui/setup/filters.js');"
                " const { preset } = setupPage.editor; return %s; }" % ausdruck
            )

        eingang = "20 * Math.log10(Math.hypot(...f.inputResponse(preset, 2, 1000)))"
        x = rechne(eingang)
        t("voller Anteil -6 dB", abs(x + 6) < 0.05, x)
        F.evaluate("Object.assign(setupPage.editor.preset.kanaele[2].mix[1], { an: true, db: 0 })")
        x = rechne(eingang)
        t("halber Anteil", abs(x + 2.5) < 0.1, x)
        x = rechne("f.matrixGain(preset, 2)")
        t("zwei Eingaenge +6 dB", abs(x - 6.02) < 0.01, x)
        F.evaluate("setupPage.redraw()")
        g.screenshot(path="/tmp/n3.png")
        F.evaluate(
            """() => {
              const { mix } = setupPage.editor.preset.kanaele[2];
              mix[1].an = false;
              mix[0].db = -6;
            }"""
        )
        x = rechne("f.totalGain(preset, 2) - f.channelGain(preset.kanaele[2], preset.amp)")
        t("Mixer -6 dB in der Kurve", abs(x + 6) < 0.01, x)
    t("keine Skriptfehler", not err, err)
finally:
    srv.kill()
    sim.kill()
    print("GESAMT", gut)
