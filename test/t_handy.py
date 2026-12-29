# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
# Handy: Wischen und Antippen darf nichts verstellen (Kalle und Fandl, 21. und 29.12.)
from lauf import *
from playwright.sync_api import sync_playwright

a, b, Z = start()
err = []
G = lambda: list(st()["regie"]["gruppen"].values())[0]
try:
    warte(fertig, 25)
    n = list(st()["regie"]["gruppen"])[0]
    with sync_playwright() as p:
        B = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        c = B.new_context(viewport={"width": 390, "height": 780}, has_touch=True, is_mobile=True)
        g = c.new_page()
        g.on("pageerror", lambda e: err.append(str(e)))
        g.goto(U)
        g.wait_for_selector(".amp .channel-row")
        g.wait_for_timeout(600)
        d = c.new_cdp_session(g)

        def wisch(x, y, dx, dy, s=12):
            d.send(
                "Input.dispatchTouchEvent",
                {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]},
            )
            for i in range(1, s + 1):
                d.send(
                    "Input.dispatchTouchEvent",
                    {
                        "type": "touchMove",
                        "touchPoints": [{"x": x + dx * i / s, "y": y + dy * i / s}],
                    },
                )
                g.wait_for_timeout(15)
            d.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            g.wait_for_timeout(400)

        meld = lambda: g.locator("#message").is_visible()
        t("startet gesperrt", g.inner_text("#lock-toggle") == "Bedienen")
        t(
            "Uebersicht ohne Schieber",
            g.locator("#groups input:visible").count() == 0
            and g.locator("#page-overview .mute:visible").count() == 0,
        )
        t("kein Alles stumm oben", g.locator("#header #mute-all").count() == 0)
        t("Setup nicht in der Leiste", not g.locator('#nav a[href="#setup"]').is_visible())
        g.screenshot(path="/tmp/p1.png")
        g.locator("#groups .group-card").first.tap()
        g.wait_for_timeout(400)
        t(
            "Blatt offen, noch gesperrt",
            g.locator("#group-sheet").is_visible()
            and g.locator("#group-sheet .stepper button").first.is_disabled(),
        )
        g.screenshot(path="/tmp/p2.png")
        g.locator('#group-sheet button:has-text("Bedienen")').tap()
        g.wait_for_timeout(400)
        r = lambda: g.locator("#group-sheet input[type=range]").first.bounding_box()
        q = r()
        griff = g.evaluate(
            "(()=>{const i=document.querySelector('#group-sheet input[type=range]'),r=i.getBoundingClientRect();return r.left+11+(i.value-i.min)/(i.max-i.min)*(r.width-22)})()"
        )
        y = q["y"] + q["height"] / 2
        g.touchscreen.tap(q["x"] + 15, y)
        g.wait_for_timeout(500)
        t("Tippen auf die Bahn tut nichts", G()["gain"] == 0, G()["gain"])
        wisch(q["x"] + 20, y, 60, 0)
        t("Wischen auf der Bahn tut nichts", G()["gain"] == 0, G()["gain"])
        wisch(griff, y, 8, 150)
        t("Senkrecht ueber den Griff tut nichts", G()["gain"] == 0, G()["gain"])
        wisch(griff, y, -60, 0)
        t("Griff ziehen verstellt", warte(lambda: -20 < G()["gain"] < -1, 5), G()["gain"])
        g.screenshot(path="/tmp/p3.png")
        v = G()["gain"]
        g.wait_for_timeout(1000)
        g.locator("#group-sheet .stepper button").first.tap()
        t("Minus genau 0,5 dB", warte(lambda: G()["gain"] == v - 0.5, 5), (v, G()["gain"]))
        g.locator('#group-sheet button:has-text("Rückgängig")').tap()
        g.wait_for_timeout(500)
        g.locator("#group-sheet .mute").tap()
        t("Mute im Blatt", warte(lambda: amp("CVR 127.0.0.1")["ist"]["mute/0"] == 1))
        g.locator('#group-sheet button:has-text("Fertig")').tap()
        g.wait_for_timeout(300)
        t("Karte zeigt Stumm", "tumm" in g.locator("#groups .group-card").first.inner_text())
        g.screenshot(path="/tmp/p4.png")
        g.evaluate("(() => { const now = Date.now; Date.now = () => now() + 121000; })()")
        g.wait_for_timeout(5600)
        t("sperrt nach 2 Minuten", g.inner_text("#lock-toggle") == "Bedienen")
        g.goto(U + "/#gruppen")
        g.wait_for_timeout(800)
        k = g.locator("#page-groups .stepper button").first.bounding_box()
        wisch(k["x"] + 10, k["y"] + 10, 0, -120)
        t("Scrollen ueber gesperrte Knoepfe meldet nichts", not meld())
        g.evaluate("document.querySelector('#main').scrollTop=0")
        g.locator("#page-groups .segmented button").nth(1).tap(force=True)
        g.wait_for_timeout(200)
        t("Antippen meldet Sperre", meld())
        u = g.locator("#message").bounding_box()
        t("Meldung oben, Leiste unten frei", u["y"] + u["height"] < 200, u)
        g.screenshot(path="/tmp/p5.png")
        g.locator('#nav a[href="#programm"]').tap()
        g.wait_for_timeout(300)
        t("Leiste sofort bedienbar", g.locator("#page-program").is_visible())
        g.wait_for_timeout(2600)
        t("Meldung nach 2,5 s weg", not meld())
        g.screenshot(path="/tmp/p6.png")
        g.goto(U + "/#amp/CVR%20127.0.0.1")
        g.wait_for_timeout(900)
        t(
            "Amp: Kanaele zugeklappt",
            g.locator(".channel-panel .channel-details:visible").count() == 0,
        )
        g.screenshot(path="/tmp/p7.png")
        g.locator(".channel-header").nth(1).tap()
        g.wait_for_timeout(300)
        t("ein Kanal offen", g.locator(".channel-panel .channel-details:visible").count() == 1)
        t(
            "kein Querscrollen",
            g.evaluate(
                "document.querySelector('#main').scrollWidth<=document.querySelector('#main').clientWidth"
            ),
        )
    t("keine Skriptfehler", not err, err)
finally:
    a.kill()
    b.kill()
    print("GESAMT", gut)
