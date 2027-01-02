# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Import of a whole library: nothing old may get lost, and one bad file must not stop the rest."""

import base64
import io
import os
import tempfile
import zipfile

from checks import check, finish

from ampcontrol.errors import UserError
from ampcontrol.formats import cvr
from ampcontrol.formats.library import write_own_format


def create_zip(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr("bibliothek/" + name, content)
    return {"daten": base64.b64encode(buffer.getvalue()).decode()}


def create_preset(name):
    return write_own_format({**cvr.neutral_preset(), "name": name})


def test_old_versions(library, paths):
    for name in ("first", "second", "third"):
        result = library.import_zip(create_zip({"Eigene/A.json": create_preset(name)}))
    check("replaced", result["ersetzt"] == 1, result)
    folder = paths.LIBRARY / "Eigene"
    current = (folder / "A.json").read_bytes()
    kept = {path.read_bytes() for path in folder.glob("A.json.*.alt")}
    check("the new one counts", current == create_preset("third"))
    check("all older ones are kept", kept == {create_preset("first"), create_preset("second")})


def test_bad_names(library, paths):
    preset = create_preset("x")
    bad = [f"Eigene/{'x' * 300}.json", "Eigene/A.json/B.json", "Eigene/CON.json", "Eigene/a:b.json"]
    result = library.import_zip(create_zip({**dict.fromkeys(bad, preset), "Eigene/Z.json": preset}))
    check("the good one is there", (paths.LIBRARY / "Eigene" / "Z.json").exists(), result)
    check("the others are named", len(result["uebergangen"]) == len(bad), result)
    try:
        library.import_zip(create_zip({bad[1]: preset}))
        text = ""
    except UserError as error:
        text = str(error)
    check("nothing readable: says what was skipped", "B.json" in text, text)
    check("a device name of Windows is changed", paths.clean_file_name("con") == "_con")
    check("similar names stay", paths.clean_file_name("Console.1") == "Console.1")


def main():
    with tempfile.TemporaryDirectory() as folder:
        os.environ["AMPSTEUERUNG_DATEN"] = folder
        from ampcontrol.server import library, paths  # The folder is fixed at the import

        test_old_versions(library, paths)
        test_bad_names(library, paths)
    finish()


if __name__ == "__main__":
    main()
