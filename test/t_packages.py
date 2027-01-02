# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Installer and upload: no foreign code, and no file that does not belong there."""

import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from checks import check, finish

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "web"))
import check_release  # noqa: E402  needs the path above

_TAG = "v1.0"


def test_download_folder(folder):
    """Other files in the download folder must not be executed by the installer."""
    mark = folder / "executed"
    for name in ("json.py", "urllib.py"):
        (folder / name).write_text(f"open({str(mark)!r}, 'w')\n", encoding="utf-8")
    environment = {"PATH": os.environ["PATH"], "HOME": str(folder / "home")}
    environment["AMP_NICHT_STARTEN"] = "1"
    script = _ROOT / "pakete" / "linux_kopf.sh"  # Without the archive, so it stops after the checks
    subprocess.run(["sh", script], cwd=folder, env=environment, capture_output=True, check=False)
    check("the installer got past its checks", (folder / "home" / ".local").exists())
    check("a foreign json.py is not executed", not mark.exists())


def create_release(folder):
    pages, packages = folder / "release" / "neu", folder / "download"
    pages.mkdir(parents=True)
    packages.mkdir()
    checksums = []
    for name in check_release.PACKAGE_NAMES:
        (packages / name).write_text(name, encoding="utf-8")
        checksums.append(f"{name}: {hashlib.sha256(name.encode()).hexdigest()}")
    (pages / "download.html").write_text("\n".join(checksums), encoding="utf-8")
    (pages / "demo.js").write_text("const VERSION = '1.0';", encoding="utf-8")
    (pages / "index.html").write_text("x", encoding="utf-8")
    return pages, packages


def test_links(folder):
    pages, packages = create_release(folder)
    faults = list(check_release.find_faults(pages, packages, _TAG))
    check("a good release is accepted", not faults, faults)
    (pages / "index.html").unlink()
    (pages / "index.html").symlink_to("/etc/hostname")
    faults = list(check_release.find_faults(pages, packages, _TAG))
    check("a link to another file is refused", faults and "index.html" in faults[0], faults)
    (pages / "index.html").unlink()
    (folder / "linked").symlink_to(folder / "release")
    faults = list(check_release.find_faults(folder / "linked" / "neu", packages, _TAG))
    check("a linked folder, too", faults, faults)


def main():
    for test in (test_download_folder, test_links):
        with tempfile.TemporaryDirectory() as folder:
            test(Path(folder).resolve())
    finish()


if __name__ == "__main__":
    main()
