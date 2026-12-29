# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Build the public demo page and the download page into web/neu.

Run pakete/packen.sh first: the download page lists the checksums of the packages.
The demo is the real user interface with a simulated backend (demo/). All styles and
scripts are inlined, so the site consists of four self-contained files.
"""

import hashlib
import json
import os
import re
from pathlib import Path

WEB = Path(__file__).resolve().parent
PROGRAM = WEB.parent / "programm"
OUTPUT = WEB / "neu"
PACKAGES = Path(os.environ.get("OUTPUT_FOLDER", WEB.parent / "ausgabe"))

FOOTER = """
<p class="small" style="margin: 24px 0 8px">
  <a style="color: var(--ac)" href="/tools/">Alle Werkzeuge</a> ·
  <a style="color: var(--ac)" href="/?page=impressum">Impressum und Datenschutz</a>
</p>
"""
NAVIGATION = """
<a id="download-link" href="download.html">Laden</a>
<button id="feedback-open">Feedback</button>
"""
BANNER = """
<div class="notice small">
  Entwurf {version} mit Beispieldaten: Es ist kein echter Amp verbunden, alles darf verstellt
  werden. Monitor 3+4 fehlt absichtlich.
  <a href="download.html" style="color: var(--ac)">Programm für den echten Einsatz herunterladen</a>
</div>
"""


def read(path):
    return Path(path).read_text(encoding="utf-8")


def replace_once(text, old, new):
    count = text.count(old)
    if count != 1:
        raise ValueError(f"expected exactly one {old!r}, found {count}")
    return text.replace(old, new)


def program_version():
    return re.search(r'^VERSION = "([\d.]+)"', read(PROGRAM / "ampsteuerung.py"), re.M)[1]


IMPORT = re.compile(r"^import (?:\{([^}]*)\} from )?'(.+?)';\n", re.M)
EXPORT = re.compile(r"^export (?=(?:async )?(?:function|const) ([\w$]+))", re.M)


def bundle(path, included):
    """Join a module and its imports into one script, so the demo stays a single file.

    Every module becomes a function that returns its exports. That is enough for programm/ui,
    which only uses named exports and has no import cycles.
    """
    if path in included:
        return ""
    included.append(path)
    source = read(path)
    dependencies = "".join(
        bundle((path.parent / name).resolve(), included) for _, name in IMPORT.findall(source)
    )
    exports = ", ".join(EXPORT.findall(source))

    def bind(match):
        if match[1] is None:
            return ""  # Imported for its effect, which takes place when it is included
        module = included.index((path.parent / match[2]).resolve())
        names = match[1].replace(" as ", ": ")
        return f"const {{{names}}} = module{module};\n"

    body = EXPORT.sub("", IMPORT.sub(bind, source))
    number = included.index(path)
    return (
        f"{dependencies}const module{number} = (() => {{\n{body}\nreturn {{ {exports} }};\n}})();\n"
    )


def inline_assets(html, extra_modules=()):
    """Replace links to /ui/ files by their content."""
    html = re.sub(
        r'<link rel="stylesheet" href="/(ui/[\w./-]+)"\s*/?>',
        lambda m: f"<style>\n{read(PROGRAM / m[1])}</style>",
        html,
    )
    html = re.sub(
        r'<script src="/(ui/[\w./-]+)"></script>',
        lambda m: f"<script>\n{read(PROGRAM / m[1])}</script>",
        html,
    )

    def bundled(match):
        included = []
        modules = [PROGRAM / match[1], *extra_modules]
        code = "".join(bundle(module.resolve(), included) for module in modules)
        return f'<script type="module">\n{code}</script>'

    return re.sub(r'<script type="module" src="/(ui/[\w./-]+)"></script>', bundled, html)


def build_demo_script(version):
    templates = {
        name: entry["preset"]
        for name, entry in json.loads(read(WEB / "demo" / "templates.json")).items()
    }
    script = bundle(WEB / "demo" / "main.js", [])
    script = replace_once(script, "__PRESET_TEMPLATES__", json.dumps(templates, ensure_ascii=False))
    script = replace_once(script, "__VERSION__", version)
    # A classic script runs before the modules of the page. The block keeps its names private.
    return f"'use strict';\n{{\n{script}}}\n"


def build_console(html, head, version, build_id):
    site = {
        "version": version,
        "setupUrl": f"setup.html?v={build_id}",
        "versionNote": "mit Beispieldaten. Es ist kein echter Amp verbunden.",
        "quitNote": "Hier auf der Webseite gibt es nichts zu beenden.",
    }
    settings = f"<script>window.AMP_SITE = {json.dumps(site, ensure_ascii=False)};</script>"
    html = replace_once(html, "<title>Ampsteuerung</title>", "<title>Ampsteuerung Entwurf</title>")
    html = replace_once(html, "<!-- site:head -->", head + settings)
    html = replace_once(html, "<!-- site:nav -->", NAVIGATION)
    html = replace_once(html, "<!-- site:banner -->", BANNER.format(version=version))
    html = replace_once(html, "<!-- site:footer -->", FOOTER)
    html = replace_once(
        html, "<!-- site:dialog -->", read(WEB / "feedback.html").replace("0.18", version)
    )
    html = replace_once(html, 'id="library-panel"', 'id="library-panel" hidden')
    html = inline_assets(html, extra_modules=[WEB / "feedback.js"])
    return replace_once(html, "</head>", f"<style>\n{read(WEB / 'site.css')}</style></head>")


def build_download_page(version):
    def megabytes(name):
        return str(round((PACKAGES / name).stat().st_size / 1e6))

    checksums = [
        f"{path.name}: {hashlib.sha256(path.read_bytes()).hexdigest()}"
        for path in sorted(PACKAGES.iterdir())
    ]
    page = read(WEB / "download.html").replace("__V__", version)
    page = page.replace("__WIN__", megabytes("Ampsteuerung_Windows.exe"))
    page = page.replace("__AND__", megabytes("Ampsteuerung_Android.apk"))
    return page.replace("__SUM__", "<br>".join(checksums))


def main():
    version = program_version()
    demo = build_demo_script(version)
    ui_files = [*sorted(PROGRAM.glob("*.html")), *sorted((PROGRAM / "ui").rglob("*.*"))]
    sources = [demo, *map(read, ui_files)]
    # Changes with every build, so browsers never mix an old demo with a new page
    build_id = f"{version}-{hashlib.sha256(''.join(sources).encode()).hexdigest()[:6]}"
    head = (
        '<meta name="robots" content="noindex,nofollow">'
        f'<script src="demo.js?v={build_id}"></script>'
    )

    setup = replace_once(read(PROGRAM / "setup.html"), "<!-- site:head -->", head)
    pages = {
        "index.html": build_console(read(PROGRAM / "index.html"), head, version, build_id),
        "setup.html": inline_assets(setup),
        "demo.js": demo,
        "download.html": build_download_page(version),
    }
    OUTPUT.mkdir(exist_ok=True)
    for name, content in pages.items():
        (OUTPUT / name).write_text(content, encoding="utf-8")
    print(version)


if __name__ == "__main__":
    main()
