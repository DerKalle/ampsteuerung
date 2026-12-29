# Ampsteuerung - control program for CVR DSP-3004 and IPD 2400
# Copyright (C) 2026 Tobias McFadden
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published
# by the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.
"""icpreset.py 0.1 - liest IntelliDrive-Presets (.icpreset) sicher ein, ohne Code auszufuehren."""

import base64
import collections
import hashlib
import io
import pickle
import zipfile

KEY = b"bcvekjwsvkdjbcksdjnvbjcnskdjscbjvenrckjhbreijntcjshdbvdkjfnvcsjdnvlgdkjvbcsjdcndlfkjvbsdkjcnskvhjdtbkvjcsnecjhdrnkcjsnekscjnrvdljfncbskjrdbnkdjgbvsckjdncvdktgjnsldcnkfjnvdkjfnv"
Key = collections.namedtuple("Key", "struct_id member_id channel num")


class _Sicher(pickle.Unpickler):
    def find_class(self, modul, name):
        if name == "Key" and modul in ("data_model", "d_protocol", "protocol"):
            return Key
        if (modul, name) in (("copy_reg", "_reconstructor"), ("copyreg", "_reconstructor")):
            return _rekonstruieren
        if (modul, name) in (("__builtin__", "tuple"), ("collections", "OrderedDict")):
            return {"tuple": tuple, "OrderedDict": dict}[name]
        raise pickle.UnpicklingError(f"nicht erlaubt: {modul}.{name}")


def _rekonstruieren(cls, basis, zustand):
    if cls is Key and basis is tuple:
        return tuple.__new__(Key, zustand)
    raise pickle.UnpicklingError("nicht erlaubt: Rekonstruktion")


def _entschluesseln(d):
    try:
        e = base64.urlsafe_b64decode(d)
        k = bytes((256 + e[i] - KEY[i % len(KEY)]) % 256 for i in range(len(e)))
        base64.b64decode(k, validate=True)
        return k
    except Exception:
        return d


def lesen(daten):
    """bytes einer .icpreset -> {Key: Wert}. Wirft ValueError, wenn nicht lesbar."""
    if daten[:2] == b"PK":
        z = zipfile.ZipFile(io.BytesIO(daten))
        n = [x for x in z.namelist() if x.lower().endswith(".icpreset")] or z.namelist()
        daten = z.read(n[0])
    for versuch in (lambda d: base64.b64decode(_entschluesseln(d)), lambda d: d):
        try:
            roh = versuch(daten)
            return _Sicher(io.BytesIO(roh), encoding="latin1").load()
        except Exception:
            continue
    raise ValueError("nicht lesbar")


def fingerabdruck(werte):
    """Inhalt ohne Namen und interne Felder, fuer Dubletten."""
    teile = sorted(
        (tuple(k), repr(v))
        for k, v in werte.items()
        if k[0] != 255 and not (k[0] == 9 and k[1] == 16)
    )
    return hashlib.sha1(repr(teile).encode()).hexdigest()[:16]
