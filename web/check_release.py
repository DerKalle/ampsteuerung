# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Check that the packages of a release belong to web/neu: check_release.py FOLDER TAG

Used before the upload to the web server, so that the page never offers a package with a wrong
checksum or of another version.
"""

import hashlib
import re
import sys
from pathlib import Path

PAGES = Path(__file__).resolve().parent / "neu"
PACKAGE_NAMES = {
    "Ampsteuerung_Android.apk",
    "Ampsteuerung_Linux.sh",
    "Ampsteuerung_Mac.zip",
    "Ampsteuerung_Quelltext.zip",
    "Ampsteuerung_Windows.exe",
}


def find_faults(folder, tag):
    page = (PAGES / "download.html").read_text(encoding="utf-8")
    demo = (PAGES / "demo.js").read_text(encoding="utf-8")
    names = {path.name for path in folder.iterdir()}
    if names != PACKAGE_NAMES:
        yield f"wrong packages: {sorted(names ^ PACKAGE_NAMES)}"
    if tag.lstrip("v") not in re.findall(r"\d+\.\d+", demo):
        yield f"the demo is not version {tag}"
    for path in sorted(folder.iterdir()):
        checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        if f"{path.name}: {checksum}" not in page:
            yield f"{path.name}: checksum is not on the download page"


def main():
    faults = list(find_faults(Path(sys.argv[1]), sys.argv[2]))
    print("\n".join(faults) or "All packages belong to the download page.")
    sys.exit(1 if faults else 0)


if __name__ == "__main__":
    main()
