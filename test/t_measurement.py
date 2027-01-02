# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Measurement files of REW: a wrong curve suggests a wrong delay, so doubtful files are refused."""

import math
import os
import tempfile
from pathlib import Path

from checks import check, finish

from ampcontrol.formats.common import PresetError
from ampcontrol.formats.measurement import create_measurement

_LEVEL = 75.25
_DELAY_MS = 3
HEADER = "* Measurement data measured by REW\n* Freq(Hz) SPL(dB) Phase(degrees)\n"


def create_rows(start=20.0, count=600):
    """[Hz, dB, degrees] of a loudspeaker 1 m away."""
    frequencies = [start * 2 ** (i / 60) for i in range(count)]
    return [(f, _LEVEL, (-0.36 * f * _DELAY_MS + 180) % 360 - 180) for f in frequencies]


def write(rows, *, separator="\t", comma=".", group="", header=HEADER):
    def number(value):
        text = f"{value:,.3f}".replace(",", "_").replace(".", comma)
        return text.replace("_", group)

    return header + "\n".join(separator.join(map(number, row)) for row in rows) + "\n"


def read(text):
    return create_measurement("B18", [{"text": text}])["punkte"]


def is_right(points):
    def expected(frequency):
        return -0.36 * frequency * _DELAY_MS

    is_level_right = all(abs(level - _LEVEL) < 0.01 for _, level, _ in points)
    low = [(phase - expected(f) + 180) % 360 - 180 for f, _, phase in points if f < 1000]
    return len(points) > 400 and is_level_right and all(abs(fault) < 3 for fault in low)


def test_good_files():
    rows = create_rows()
    files = {
        "tab and point": write(rows),
        "spaces": write(rows, separator=" "),
        "commas between the columns": write(rows, separator=","),
        "comma and space": write(rows, separator=", "),
        "German numbers with tabs": write(rows, comma=","),
        "German numbers with semicolons": write(rows, separator=";", comma=","),
        "from high to low": write(rows[::-1]),
        "a date at the top": write(rows, header="2026-12-30 18:00 Lager\n48000 Hz\n"),
        "a row for 0 Hz": write([(0, -120, 0), *rows]),
        "Windows line ends": write(rows).replace("\n", "\r\n"),
        "other comments (.frd)": write(rows, header='" a comment\n'),
        "a fourth column": write([(*row, 0.5) for row in rows], separator=","),
    }
    for name, text in files.items():
        check(f"{name}", is_right(read(text)))


def refusal(text):
    try:
        read(text)
    except PresetError as error:
        return str(error)
    return ""


def test_refused_files():
    rows = create_rows()
    high_rows = create_rows(1000, 250)
    hertz = [round(f) for f, _, _ in rows[200:]]
    damaged = write(rows).split("\n")
    damaged[300] = damaged[300].split("\t")[0]
    thousands = "number format"
    files = {
        "no phase": (write([(f, level, 0) for f, level, _ in rows]), "keine Phase"),
        "only two columns": (write([row[:2] for row in rows]), "mit Phase"),
        "comma for everything": (write(rows, separator=",", comma=","), thousands),
        "20,75,-12 and 20,5,75,2,-12,3": (
            write(rows, separator=",", comma=",").replace(",000", ""),
            thousands,
        ),
        "1,234.5": (write(rows, group=","), thousands),
        "1.234,5": (write(rows, comma=",", group="."), thousands),
        "1'234.5": (write(rows, group="'"), thousands),
        "1 234,5": (write(rows, comma=",", group=" "), thousands),
        "1 234,5 with a narrow space": (write(rows, comma=",", group="\u202f"), thousands),
        "1,234.5 and commas between": (write(rows, separator=",", group=","), thousands),
        "1,234.5 from 1 kHz": (write(high_rows, group=","), thousands),
        "1,234.5 from high to low": (write(rows[::-1], group=","), thousands),
        "1,234 without decimals": ("".join(f"{f:,}\t75\t{f % 99}\n" for f in hertz), thousands),
        "a damaged row": ("\n".join(damaged), "nicht lesbar"),
    }
    for name, (text, reason) in files.items():
        answer = refusal(text)
        check(f"{name}: refused", reason in answer, answer)


def test_impossible_numbers():
    """These stopped the program or made all measurements unreadable."""
    for text in ("nan", "inf", "-inf", "1e999"):
        for column in (1, 2):
            rows = [list(map(str, row)) for row in create_rows()]
            rows[50][column] = text
            answer = refusal("\n".join(" ".join(row) for row in rows))
            check(f"{text} in column {column + 1}: refused", "nicht lesbar" in answer, answer)
    rows = create_rows()
    rows[50] = (rows[50][0], _LEVEL, 1e30)
    points = read("\n".join(" ".join(map(str, row)) for row in rows))
    check("an endless phase ends", all(math.isfinite(point[2]) for point in points))


def test_stored_files():
    with tempfile.TemporaryDirectory() as folder:
        os.environ["AMPSTEUERUNG_DATEN"] = folder
        from ampcontrol.server import library, paths  # The folder is fixed at the import

        text = write(create_rows())
        for _ in range(3):
            request = {"box": "B18", "teile": [{"text": text}], "ersetzen": True}
            library.save_measurement(request)
            library.remove_measurement({"box": "B18"})
        hidden = list(Path(paths.MEASUREMENTS).glob("*.alt"))
        check("removed measurements never replace each other", len(hidden) == 3, hidden)
        library.save_measurement(request)
        for name, content in (
            ("nan", '{"format": "tmf-messung/1", "punkte": [[20, NaN, 0]]}'),
            ("list", "[]"),
            ("half", '{"format": '),
        ):
            (paths.MEASUREMENTS / f"{name}.json").write_text(content, encoding="utf-8")
        names = list(library.read_measurements())
        check("damaged files do not hide the others", names == ["B18"], names)


def main():
    test_good_files()
    test_refused_files()
    test_impossible_numbers()
    test_stored_files()
    finish()


if __name__ == "__main__":
    main()
