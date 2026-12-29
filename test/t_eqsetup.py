# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
# Der Gruppen-EQ muss im Setup als gestrichelte Linie und im Eingangs-EQ zu sehen sein (Kalle 28.12. 20:00)
from lauf import *
from playwright.sync_api import sync_playwright

C = "CVR 127.0.0.1"
srv, sim, Z = start()
err = []
try:
    warte(fertig, 25)
    n = list(st()["regie"]["gruppen"])[0]
    post("/gruppe/eq", gruppe=n, band=1, hz=315, db=-6, q=1.4)
    t(
        "EQ im Amp",
        warte(lambda: amp(C)["ist"].get("eqdb/0/1") == -6) and warte(fertig),
        amp(C)["ist"],
    )
    t(
        "umgangener Eingangs-EQ wird gemeldet",
        "umgangen" in amp(C)["eq_aus"] or "aus" in amp(C)["eq_aus"],
        amp(C)["eq_aus"],
    )
    r = post("/live/start", ip="127.0.0.1")
    d = r["doc"]
    [k["ein"].update(aus=False) for k in d["kanaele"]]
    post("/live/setzen", preset=d, nr=r["nr"], ja=True)
    post("/live/ende")
    t("eingeschaltet", warte(lambda: not amp(C)["eq_aus"], 15), amp(C)["eq_aus"])
    with sync_playwright() as p:
        B = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        g = B.new_page(viewport={"width": 1300, "height": 900})
        g.on("pageerror", lambda e: err.append(str(e)))
        g.on("dialog", lambda d: d.accept())
        for art in ("Stand in Ruhe bearbeiten", "Live an der Anlage"):
            g.goto(U + "/#amp/" + C)
            g.reload()
            g.click("text=Im Setup bearbeiten")
            f = g.frame_locator("#setup")
            f.locator('#dialog button:has-text("%s")' % art).click()
            g.wait_for_timeout(3000)
            F = [x for x in g.frames if x.url.endswith("/setup")][0]
            t(
                art + ": gestrichelt",
                f.locator(".with-input-eq").count() == 1,
                F.evaluate("JSON.stringify(setupPage.editor.preset)"),
            )
            x = F.evaluate(
                "setupPage.editor.preset.kanaele[0].ein.eq.filter(b=>b.an&&b.db).map(b=>[Math.round(b.hz),b.db])"
            )
            t(art + ": Filter im Eingangs-EQ", [315, -6] in x, x)
            if art[0] == "L":
                f.locator("#live-end").click()
    t("keine Skriptfehler", not err, err)
finally:
    srv.kill()
    sim.kill()
    print("GESAMT", gut)
