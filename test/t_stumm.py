# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
# "Alles stumm" steht nur unter Programm und fragt immer nach; ein zweites Mal wirkt auch, wenn ein Kanal wieder offen ist (Befund REVIEW R-60)
from lauf import *
from playwright.sync_api import sync_playwright

C = "CVR 127.0.0.1"
m = lambda k, i=C: amp(i)["ist"]["mute/%d" % k]
alle = lambda: warte(
    lambda: all(x["ist"]["mute/%d" % k] == 1 for x in st()["amps"] for k in range(x["kanaele"]))
)
a, b, Z = start()
err = []
try:
    warte(fertig, 25)
    with sync_playwright() as p:
        B = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        g = B.new_page(viewport={"width": 1280, "height": 860})
        g.on("pageerror", lambda e: err.append(str(e)))
        g.goto(U + "/#programm")
        g.wait_for_selector("#mute-all")
        g.click("#lock-toggle")
        g.wait_for_timeout(500)
        zwei = lambda: (g.click("#mute-all"), g.wait_for_timeout(300), g.click("#dialog .active"))
        g.click("#mute-all")
        g.click('#dialog button:has-text("Abbrechen")')
        g.wait_for_timeout(500)
        t("Abbrechen schaltet nichts", m(0) == 0)
        zwei()
        t("alles stumm", alle())
        g.wait_for_timeout(500)
        post("/setzen", amp=C, p="mute/0", wert=0)
        warte(lambda: m(0) == 0)
        g.wait_for_timeout(500)
        t("Knopf wieder Alles stumm", g.inner_text("#mute-all") == "Alles stumm …")
        zwei()
        t("zweites Mal schaltet stumm", warte(lambda: m(0) == 1))
        g.wait_for_timeout(600)
        t("Knopf: Wieder an", g.inner_text("#mute-all") == "Wieder an …", g.inner_text("#mute-all"))
        g.click("#mute-all")
        g.click("#dialog .primary")
        t(
            "nur der zuletzt offene geht auf",
            warte(lambda: m(0) == 0)
            and warte(fertig)
            and [m(k) for k in range(1, 4)] == [1, 1, 1]
            and m(0, "IPD 127.0.0.3") == 1,
            [m(k) for k in range(4)],
        )
        post("/alles/stumm", an=True)
        post("/alles/stumm", an=True)
        alle()
        warte(fertig)
        post("/alles/stumm", an=False)
        t("Doppelt gedrueckt merkt sich den Stand", warte(lambda: m(0) == 0))
        g.wait_for_timeout(500)
        zwei()
        alle()
        g.wait_for_timeout(300)
        g.click("#undo")
        t("Undo danach", warte(lambda: m(0) == 0) and m(1) == 1)
    t("keine Skriptfehler", not err, err)
finally:
    a.kill()
    b.kill()
    print("GESAMT", gut)
