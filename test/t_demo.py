# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
# The public demo page. Build it first: python3 web/build.py
import os
import subprocess
import time

from playwright.sync_api import sync_playwright

s = subprocess.Popen(
    ["python3", "-m", "http.server", "8899"],
    cwd=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web", "neu"),
    stdout=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL,
)
time.sleep(1)
gut = [0, 0]


def t(n, ok, x=""):
    gut[0 if ok else 1] += 1
    print("ok    " if ok else "FEHLER", n, "" if ok else x)


try:
    with sync_playwright() as p:
        B = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        er = []
        dl = []
        g = B.new_page(viewport={"width": 1300, "height": 900})
        g.on("pageerror", lambda e: er.append(str(e)))
        g.on("dialog", lambda d: (dl.append(d.message), d.accept()))
        g.goto("http://localhost:8899/index.html")
        g.wait_for_selector(".amp .channel-row")
        g.wait_for_timeout(800)
        g.goto("http://localhost:8899/index.html#amp/CVR 10.10.0.21")
        g.wait_for_timeout(700)
        g.click("text=Im Setup bearbeiten")
        f = g.frame_locator("#setup")
        f.locator('#dialog button:has-text("Stand in Ruhe")').click()
        g.wait_for_timeout(900)
        F = [x for x in g.frames if "setup.html" in x.url][0]
        t(
            "Gruppen-EQ Main gestrichelt im Setup",
            f.locator(".with-input-eq").count() == 1
            and [315, -3]
            in F.evaluate(
                "setupPage.editor.preset.kanaele[0].ein.eq.filter(b=>b.an).map(b=>[b.hz,b.db])"
            ),
        )
        F.evaluate("setupPage.selectChannel(1); setupPage.redraw()")
        t(
            "auch am Sub, aus zwei Eingaengen",
            f.locator(".with-input-eq").count() == 1
            and "Eingänge 1+2" in f.locator("#chart").inner_html(),
        )
        g.screenshot(path="/tmp/d0.png")
        g.goto("http://localhost:8899/index.html#uebersicht")
        g.reload()
        g.wait_for_timeout(500)
        g.goto("http://localhost:8899/index.html#amp/CVR 10.10.0.21")
        g.wait_for_timeout(700)
        g.locator("#lock-toggle").click()
        g.locator('#page-amp button:has-text("In den Standby")').click()
        g.locator("#dialog .primary").click()
        g.wait_for_timeout(900)
        g.locator('#page-amp button:has-text("Einschalten")').click()
        x = g.inner_text("#dialog")
        t("Standby nennt Kanaele", "Danach offen: 1" in x, x)
        g.locator("#dialog .primary").click()
        g.wait_for_timeout(900)
        t(
            "wieder offen",
            g.evaluate("fetch('/stand').then(r=>r.json()).then(s=>s.amps[0].ist['mute/0'])") == 0,
        )
        g.click("text=Im Setup bearbeiten")
        f = g.frame_locator("#setup")
        f.locator('#dialog button:has-text("Live an der Anlage")').click()
        f.locator("#live").wait_for()
        g.wait_for_timeout(1000)
        F = [x for x in g.frames if "setup.html" in x.url][0]
        t(
            "Live: Preset",
            "Top12 + Sub18" in f.locator("#live-title").inner_text(),
            f.locator("#live-title").inner_text(),
        )
        t("Messwerte", "Ausgang" in f.locator("#live-channels").inner_text())
        q = f.locator("#field-trim")
        q.fill("-9")
        q.press("Tab")
        g.wait_for_timeout(900)
        t(
            "Aenderungen gezaehlt (gleiche Kanaele gehen mit)",
            f.locator("#changes").inner_text() == "2 Änderungen",
            f.locator("#changes").inner_text(),
        )
        q = f.locator("#field-trim")
        q.fill("0")
        q.press("Tab")
        g.wait_for_timeout(900)
        t("Nachfrage", len(dl) == 1 and "9 dB lauter" in dl[0], dl)
        f.locator("#show-input").click()
        g.wait_for_timeout(300)
        F.evaluate(
            """() => {
              const { changeValue, editor, redraw, selectChannel } = setupPage;
              const band = { an: true, typ: "Glocke", hz: 1000, db: -5, q: 1 };
              changeValue("ein.aus", false);
              changeValue("ein.eq.0", band);
              editor.side = "output";
              selectChannel(0);
              redraw();
            }"""
        )
        g.wait_for_timeout(800)
        t("Eingangs-EQ gestrichelt", f.locator(".with-input-eq").count() == 1)
        F.evaluate(
            """() => {
              const { changeValue, editor, redraw } = setupPage;
              const bands = editor.preset.kanaele[0].ein.eq;
              changeValue(`ein.eq.${bands.findIndex((band) => band.hz === 315)}.db`, -7);
              redraw();
            }"""
        )
        g.wait_for_timeout(900)
        t(
            "Aenderung im Setup erscheint in der Gruppe",
            g.evaluate("fetch('/stand').then(r=>r.json()).then(s=>s.regie.gruppen.Main.A[1].db)")
            == -7,
            g.evaluate(
                "fetch('/stand').then(r=>r.json()).then(s=>JSON.stringify(s.regie.gruppen.Main.A))"
            ),
        )
        g.screenshot(path="/tmp/d1.png")
        f.locator("#live-end").click()
        F.evaluate("setupPage.markSaved()")
        f.locator("#find-amps").click()
        g.wait_for_timeout(700)
        f.locator('#amps button:has-text("Preset laden")').first.click()
        f.locator('#dialog button:has-text("Monitor 12")').click()
        f.locator("#load-slot").click()
        g.wait_for_timeout(900)
        t(
            "Preset geladen",
            F.evaluate("setupPage.editor.preset.name") == "Monitor 12",
            F.evaluate("setupPage.editor.preset.name"),
        )
        f.locator("#assemble").first.click()
        sel = f.locator("#dialog select")
        t(
            "Boxen da",
            "Sub18_95" in f.locator("#dialog").inner_text()
            or "Sub18_95" in sel.nth(1).inner_text(),
        )
        sel.nth(1).select_option("Top12_95")
        sel.nth(3).select_option("Sub18_95")
        f.locator("#dialog button.primary").click()
        g.wait_for_timeout(900)
        t(
            "zusammengestellt",
            F.evaluate("setupPage.editor.preset.kanaele[1].name") == "Sub18_95",
            F.evaluate("setupPage.editor.preset.name"),
        )
        f.locator("#send").click()
        f.locator('#dialog button:has-text("Übertragen")').click()
        g.wait_for_timeout(900)
        t(
            "uebertragen, ohne zweites Fenster",
            "angekommen" in f.locator("#message").inner_text()
            and not f.locator("#dialog").is_visible(),
            f.locator("#message").inner_text(),
        )
        t("keine Skriptfehler", not er, er)
finally:
    s.kill()
    print("GESAMT", gut)
