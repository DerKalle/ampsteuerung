# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
# Umgangenen Eingangs-EQ von der Gruppenseite aus einschalten
from lauf import *
from playwright.sync_api import sync_playwright

C = "CVR 127.0.0.1"
srv, sim, Z = start()
err = []
aus = lambda: [amp(C)["ist"].get("einaus/%d" % k) for k in range(4)]
try:
    warte(fertig, 25)
    n = list(st()["regie"]["gruppen"])[0]
    r = post("/live/start", ip="127.0.0.1")
    d = r["doc"]
    d["kanaele"][0]["ein"]["eq"][0].update(an=True, typ="Glocke", hz=200, db=-5, q=1)
    [k["ein"].update(aus=True) for k in d["kanaele"]]
    post("/live/setzen", preset=d, nr=r["nr"], ja=True)
    post("/live/ende")
    vor = [1] * 4
    t("alle umgangen", warte(lambda: aus() == vor, 15), aus())
    post("/gruppe/eq", gruppe=n, band=1, hz=315, db=-6, q=1.4)
    warte(fertig)
    warte(lambda: amp(C)["mess"].get("ein_aus") and amp(C)["ist"]["eqdb/0/1"] == -6)
    time.sleep(1.5)
    x = amp(C)["mess"]["ein_aus"]
    t("nennt alten Filter, nicht den der Gruppe", [y["hz"] for y in x[0]] == [200], x)
    with sync_playwright() as p:
        B = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        g = B.new_page(viewport={"width": 1200, "height": 900})
        g.on("pageerror", lambda e: err.append(str(e)))
        g.goto(U + "/#gruppen")
        k = g.locator('button:has-text("Eingangs-EQ einschalten")')
        k.wait_for()
        t("gesperrt ohne Bedienen", k.is_disabled())
        g.click("#lock-toggle")
        g.wait_for_timeout(600)
        k.click()
        x = g.inner_text("#dialog")
        t("Dialog nennt 200 Hz", "200 Hz" in x and "315" not in x, x)
        g.screenshot(path="/tmp/e1.png")
        g.click("#dialog .primary")
        q = {w[0] for m in amp(C)["mess"]["weg"] for w in m["q"]}
        t(
            "eingeschaltet, nur speisende Eingaenge",
            warte(lambda: aus() == [0 if i in q else 1 for i in range(4)]) and warte(fertig),
            aus(),
        )
        g.wait_for_timeout(1800)
        t(
            "Hinweis fuer diesen Amp weg",
            "CVR Rack links"
            not in (
                g.inner_text("#page-groups .notice.row")
                if g.locator("#page-groups .notice.row").is_visible()
                else ""
            ),
        )
        post("/undo")
        t("Rueckgaengig", warte(lambda: aus() == vor), aus())
    t("keine Skriptfehler", not err, err)
finally:
    srv.kill()
    sim.kill()
    print("GESAMT", gut)
