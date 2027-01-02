# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Check that the packages of a release belong to web/neu: check_release.py PAGES PACKAGES TAG

Used before the upload to the web server, so that the page never offers a package with a wrong
checksum or of another version.
"""

import hashlib
import sys
from pathlib import Path

PACKAGE_NAMES = {
    "Ampsteuerung_Android.apk",
    "Ampsteuerung_Linux.sh",
    "Ampsteuerung_Mac.zip",
    "Ampsteuerung_Quelltext.zip",
    "Ampsteuerung_Windows.exe",
}


def find_links(pages, folder):
    """A link could put a file of the build computer on the public web server."""
    places = [pages, *pages.parents, *pages.rglob("*"), folder, *folder.rglob("*")]
    return [str(path) for path in places if path.is_symlink()]


def find_faults(pages, folder, tag):
    links = find_links(pages, folder)
    if links:
        yield f"links are not allowed: {links}"
        return
    page = (pages / "download.html").read_text(encoding="utf-8")
    demo = (pages / "demo.js").read_text(encoding="utf-8")
    names = {path.name for path in folder.iterdir()}
    if names != PACKAGE_NAMES:
        yield f"wrong packages: {sorted(names ^ PACKAGE_NAMES)}"
    if f"const VERSION = '{tag.lstrip('v')}';" not in demo:
        yield f"the demo is not version {tag}"
    for path in sorted(folder.iterdir()):
        checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        if f"{path.name}: {checksum}" not in page:
            yield f"{path.name}: checksum is not on the download page"


def main():
    faults = list(find_faults(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]))
    print("\n".join(faults) or "All packages belong to the download page.")
    sys.exit(1 if faults else 0)


if __name__ == "__main__":
    main()
