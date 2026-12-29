# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
# Gruppen-EQ gehoert in die Eingaenge vor der Matrix (REVIEW R-76, Kalle 28.12.)
from lauf import *
from playwright.sync_api import sync_playwright

C = "CVR 127.0.0.1"
D = "CVR 127.0.0.2"
I = "IPD 127.0.0.3"
srv, sim, Z = start()
err = []
db = lambda i=C: [amp(i)["ist"].get("eqdb/%d/0" % k) for k in range(amp(i)["kanaele"])]
G = lambda: st()["regie"]["gruppen"]


def matrix(zeilen):
    r = auftrag("/amp/lesen", amp="CVR", ip="127.0.0.1")
    p = (r.get("ergebnis") or r)["preset"]
    for k, z in enumerate(zeilen):
        for q in range(4):
            p["kanaele"][k]["mix"][q] = {"an": q in z, "db": 0}
    r = auftrag("/amp/senden", amp="CVR", ip="127.0.0.1", preset=p, mute="vorher")
    warte(
        lambda: (
            amp(C)["alter_ms"] is not None
            and not amp(C)["leih"]
            and [[x[0] for x in w["q"]] for w in (amp(C)["mess"].get("weg") or [])] == zeilen
        ),
        20,
    )
    return r


try:
    warte(fertig, 25)
    r = matrix([[0], [0], [1], [1]])
    t(
        "Matrix wie Barth_BX1250",
        [[x[0] for x in w["q"]] for w in amp(C)["mess"]["weg"]] == [[0], [0], [1], [1]],
        r,
    )
    vor = db()
    post(
        "/gruppen",
        gruppen={
            "Tops": [C + "/0", C + "/2"],
            "Subs": [C + "/1", C + "/3"],
            "Rest": [D + "/%d" % k for k in range(4)] + [I + "/0", I + "/1"],
        },
    )
    warte(fertig)
    post("/gruppe/eq", gruppe="Tops", band=0, hz=1000, db=-6, q=1)
    t("in Eingang 1 und 2", warte(lambda: db()[:2] == [-6, -6]) and warte(fertig), db())
    t("Eingang 3 und 4 unberuehrt", db()[2:] == vor[2:], (vor, db()))
    t(
        "Subs zeigen denselben EQ",
        G()["Subs"]["A"][0]["db"] == -6
        and G()["Subs"]["eq_benutzt"]
        and G()["Rest"]["A"][0]["db"] == 0,
    )
    post("/gruppe/eq", gruppe="Subs", band=0, db=-3)
    t(
        "von der anderen Seite genauso",
        warte(lambda: db()[:2] == [-3, -3]) and G()["Tops"]["A"][0]["db"] == -3,
        db(),
    )
    warte(fertig)
    post("/undo")
    t(
        "Undo in beiden Gruppen",
        warte(lambda: db()[:2] == [-6, -6])
        and G()["Tops"]["A"][0]["db"] == -6
        and G()["Subs"]["A"][0]["db"] == -6,
        db(),
    )
    warte(fertig)
    post("/gruppe/eq", gruppe="Rest", band=0, hz=500, db=-4, q=1)
    t("IPD weiter je Kanal", warte(lambda: db(I) == [-4, -4]), db(I))
    warte(fertig)
    with sync_playwright() as p:
        B = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        g = B.new_page(viewport={"width": 1200, "height": 900})
        g.on("pageerror", lambda e: err.append(str(e)))
        g.goto(U + "/#gruppen")
        g.wait_for_selector("text=Dieser EQ gilt auch für")
        x = g.inner_text("#page-groups p.notice")
        t("Hinweis nennt die Subs", "Gruppe Subs" in x and "B18" in x, x)
        g.screenshot(path="/tmp/g1.png")
        g.click('#page-groups button:has-text("Rest")')
        g.wait_for_timeout(600)
        t("sonst kein Hinweis", not g.locator("#page-groups p.notice").is_visible())
    post("/gruppen", gruppen={"Rest": [D + "/0"]})
    t("ohne Gruppe: EQ wieder wie vorher", warte(lambda: db()[:2] == vor[:2], 15), (vor, db()))
    t("keine Skriptfehler", not err, err)
finally:
    srv.kill()
    sim.kill()
    print("GESAMT", gut)
