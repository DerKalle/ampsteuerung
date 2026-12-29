# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
from lauf import *
from playwright.sync_api import sync_playwright

a, b, Z = start()
err = []
try:
    warte(lambda: fertig() and all(x["name"] for x in st()["amps"]), 25)
    with sync_playwright() as p:
        B = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        g = B.new_page(viewport={"width": 1280, "height": 860})
        g.on("pageerror", lambda e: err.append(str(e)))
        g.on("console", lambda m: m.type == "error" and err.append(m.text))
        g.on("dialog", lambda d: d.accept())
        g.goto(U)
        g.wait_for_selector(".amp .channel-row")
        time.sleep(3)
        g.screenshot(path="/tmp/z1.png")
        t(
            "gesperrt beim Start",
            g.locator(".amp .mute").first.is_disabled()
            and g.inner_text("#lock-toggle") == "Bedienen",
        )
        g.click("#lock-toggle")
        g.wait_for_timeout(300)
        g.locator(".amp .mute").first.click()
        t("Mute in der Uebersicht", warte(lambda: amp("CVR 127.0.0.1")["ist"]["mute/0"] == 1))
        g.wait_for_timeout(300)
        g.locator(".amp .mute").first.click()
        warte(fertig)
        g.click('#groups .group-card >> [aria-label="Verhältnis Top zu Sub Alle niedriger"]')
        t("Top/Sub-Regler", warte(lambda: st()["regie"]["gruppen"]["Alle"]["balance"] == -0.5))
        g.wait_for_timeout(1200)
        g.screenshot(path="/tmp/z2.png")
        g.click("#undo")
        t("Undo-Knopf", warte(lambda: st()["regie"]["gruppen"]["Alle"]["balance"] == 0))
        t("nicht in der Kopfzeile", g.locator("#header #mute-all").count() == 0)
        g.click('a[href="#programm"]')
        g.click("#mute-all")
        g.wait_for_timeout(200)
        t(
            "erst nachfragen",
            amp("CVR 127.0.0.1")["ist"]["mute/0"] == 0 and "Rack" in g.inner_text("#dialog"),
        )
        g.click("#dialog .active")
        t("Alles stumm", warte(lambda: all(x["ist"]["mute/0"] == 1 for x in st()["amps"])))
        g.wait_for_timeout(600)
        t("Knopf: Wieder an", g.inner_text("#mute-all") == "Wieder an …", g.inner_text("#mute-all"))
        g.click("#mute-all")
        g.click("#dialog .primary")
        t("wieder offen", warte(lambda: all(x["ist"]["mute/0"] == 0 for x in st()["amps"])))
        g.click("#nav-amps a >> nth=0")
        time.sleep(28)
        g.screenshot(path="/tmp/z3.png", full_page=True)
        t(
            "Einzelansicht mit Verlauf",
            g.locator("#page-amp svg").count() == 4,
            g.locator("#page-amp svg").count(),
        )
        g.click('a[href="#gruppen"]')
        g.wait_for_timeout(500)
        x = g.locator("#page-groups svg").bounding_box()
        g.mouse.move(x["x"] + x["width"] / 3 * 1.7, x["y"] + x["height"] / 2)
        c = g.locator('circle[data-band="0"]').last.bounding_box()
        g.mouse.move(c["x"] + c["width"] / 2, c["y"] + c["height"] / 2)
        g.mouse.down()
        g.mouse.move(x["x"] + x["width"] * 0.4, x["y"] + x["height"] * 0.7, steps=8)
        g.mouse.up()
        t(
            "EQ-Punkt ziehen",
            warte(lambda: st()["regie"]["gruppen"]["Alle"]["A"][0]["db"] < -4 and fertig()),
            st()["regie"]["gruppen"]["Alle"]["A"][0],
        )
        g.wait_for_timeout(1200)
        g.click('summary:has-text("Kanäle auf Gruppen")')
        g.fill('[aria-label="Name der neuen Gruppe"]', "Subs")
        g.click("text=Anlegen")
        s = g.locator("label.assignment-row select")
        s.nth(1).select_option("Subs")
        s.nth(3).select_option("Subs")
        g.screenshot(path="/tmp/z4.png", full_page=True)
        g.click("text=Einteilung übernehmen")
        t(
            "Gruppen anlegen",
            warte(lambda: len(st()["regie"]["gruppen"].get("Subs", {}).get("kanaele", [])) == 2),
        )
        g.click('a[href="#uebersicht"]')
        g.wait_for_timeout(800)
        g.screenshot(path="/tmp/z5.png")
        g.click("#nav-amps a >> nth=0")
        g.click("text=Im Setup bearbeiten")
        f = g.frame_locator("#setup")
        f.locator("text=Stand in Ruhe bearbeiten").click(timeout=15000)
        f.locator(".tab").first.wait_for()
        g.wait_for_timeout(2500)
        g.screenshot(path="/tmp/z6.png")
        t(
            "Setup zeigt den Amp",
            f.locator("#preset-name").input_value() != "Neu",
            f.locator("#preset-name").input_value(),
        )
        t("Amps schon in der Liste", f.locator("#amps b").count() == 4)
        f.locator("button", has_text="Live …").first.click()
        f.locator("#dialog button.primary").click()
        f.locator("#live").wait_for(timeout=15000)
        g.wait_for_timeout(1500)
        g.screenshot(path="/tmp/z7.png")
        g.click('a[href="#uebersicht"]')
        g.wait_for_timeout(1000)
        t("Uebersicht laeuft neben Setup live", amp("CVR 127.0.0.1")["alter_ms"] < 500)
        g.click('a[href="#setup"]')
        g.wait_for_timeout(500)
        t("Setup bleibt stehen", f.locator("#live").is_visible())
        f.locator("#live-end").click()
        g.click('a[href="#programm"]')
        g.click("#network-access")
        g.wait_for_timeout(700)
        t(
            "Freigabe an",
            urllib.request.urlopen("http://127.0.0.1:8772/wer").status == 200
            and "http://" in g.inner_text("#network-address"),
            g.inner_text("#network-address"),
        )
        g.screenshot(path="/tmp/z8.png", full_page=True)
        h = B.new_page(viewport={"width": 390, "height": 800}, has_touch=True, is_mobile=True)
        h.on("pageerror", lambda e: err.append(str(e)))
        h.goto(U)
        h.wait_for_selector(".amp .channel-row")
        time.sleep(1)
        h.screenshot(path="/tmp/h1.png")
        h.goto(U + "/#amp/CVR%20127.0.0.1")
        h.wait_for_timeout(6000)
        h.screenshot(path="/tmp/h2.png", full_page=True)
        h.goto(U + "/#gruppen")
        h.wait_for_timeout(800)
        h.screenshot(path="/tmp/h3.png", full_page=True)
        t(
            "Handy ohne Querscrollen",
            h.evaluate(
                "document.querySelector('#main').scrollWidth<=document.querySelector('#main').clientWidth"
            ),
        )
        g.click("#quit")
        g.click("#dialog .primary")
        g.wait_for_selector("text=Programm beendet")
        t("Beenden im Browser", b.wait(15) == 0)
    t("keine Skriptfehler", not err, err[:5])
finally:
    a.kill()
    b.kill()
    print("GESAMT", gut)
