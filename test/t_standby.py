# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
from lauf import *
from playwright.sync_api import sync_playwright

a, b, Z = start()
try:
    warte(fertig, 25)
    vor = amp("CVR 127.0.0.1")["ist"]["mute/0"]
    for typ, ip in (("CVR", "127.0.0.1"), ("IPD", "127.0.0.3")):
        print(auftrag("/amp/strom", amp=typ, ip=ip, an=False).get("fehler"))
    warte(lambda: all(x["standby"] for x in st()["amps"] if x["ip"] in ("127.0.0.1", "127.0.0.3")))
    with sync_playwright() as p:
        B = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        g = B.new_page(viewport={"width": 1280, "height": 800})
        g.goto(U)
        g.wait_for_timeout(1500)
        g.screenshot(path="/tmp/s1.png")
        k = g.locator(".amp", has_text="CVR Rack links")
        t(
            "Knopf in der Uebersicht, noch gesperrt",
            k.locator('button:has-text("Einschalten")').is_visible()
            and g.inner_text("#lock-toggle") == "Bedienen",
        )
        q = k.locator(".mute").first.bounding_box()
        g.mouse.click(q["x"] + 9, q["y"] + 9)
        t(
            "Hinweis bei gesperrtem Knopf",
            "Bedienen" in g.inner_text("#message"),
            g.inner_text("#message"),
        )
        k.locator('button:has-text("Einschalten")').click()
        g.click("#dialog .primary")
        t(
            "CVR an, Stand von vorher",
            warte(
                lambda: (
                    not amp("CVR 127.0.0.1")["standby"]
                    and amp("CVR 127.0.0.1")["ist"].get("mute/0") == vor
                ),
                40,
            ),
        )
        g.wait_for_timeout(700)
        t("entsperrt", g.inner_text("#lock-toggle") == "Sperren")
        k = g.locator(".amp", has_text="IPD Delay")
        k.locator('button:has-text("Einschalten")').click()
        g.click("#dialog .primary")
        t("IPD an", warte(lambda: not amp("IPD 127.0.0.3")["standby"], 30))
        warte(fertig, 30)
        k = g.locator(".amp", has_text="CVR Rack links")
        g.wait_for_timeout(500)
        t("Knopf weg", not k.locator('button:has-text("Einschalten")').is_visible())
        k.locator(".mute").first.click()
        t("Mute-Knopf wirkt", warte(lambda: amp("CVR 127.0.0.1")["ist"]["mute/0"] == 1 - vor))
        g.set_viewport_size({"width": 390, "height": 800})
        g.screenshot(path="/tmp/s2.png")
finally:
    a.kill()
    b.kill()
    print("GESAMT", gut)
