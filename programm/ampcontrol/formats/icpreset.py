# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Container of IntelliDrive presets (.icpreset): an obfuscated pickle inside a ZIP file.

A pickle can run any code while loading, so only the few harmless types are allowed.
"""

import base64
import collections
import io
import pickle
import pickletools
import zipfile

from .common import PresetError

_OBFUSCATION_KEY = (
    b"bcvekjwsvkdjbcksdjnvbjcnskdjscbjvenrckjhbreijntcjshdbvdkjfnvcsjdnvlgdkjvbcsjdcndlfkjvbsd"
    b"kjcnskvhjdtbkvjcsnecjhdrnkcjsnekscjnrvdljfncbskjrdbnkdjgbvsckjdncvdktgjnsldcnkfjnvdkjfnv"
)
_TEXT_SIZE = 16

# Address of a value. IntelliDrive stores the values under this class.
Address = collections.namedtuple("Address", "struct_id member_id channel num")


# ---------- Reading ----------


def _reconstruct(class_, base, state):
    if class_ is Address and base is tuple:
        return tuple.__new__(Address, state)
    raise pickle.UnpicklingError("nicht erlaubt: Rekonstruktion")


_ALLOWED = {
    ("data_model", "Key"): Address,
    ("d_protocol", "Key"): Address,
    ("protocol", "Key"): Address,
    ("copy_reg", "_reconstructor"): _reconstruct,
    ("copyreg", "_reconstructor"): _reconstruct,
    ("__builtin__", "tuple"): tuple,
    ("collections", "OrderedDict"): dict,
}


class _SafeUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        try:
            return _ALLOWED[(module, name)]
        except KeyError:
            raise pickle.UnpicklingError(f"nicht erlaubt: {module}.{name}") from None


def _shift(data, sign):
    key = _OBFUSCATION_KEY
    return bytes((byte + sign * key[i % len(key)]) % 256 for i, byte in enumerate(data))


def _reveal(data):
    return base64.b64decode(_shift(base64.urlsafe_b64decode(data), -1), validate=True)


def _hide(pickled):
    return base64.urlsafe_b64encode(_shift(base64.b64encode(pickled), 1))


def _unpack(data):
    """Content of the ZIP file. Old files come without it."""
    if data[:2] != b"PK":
        return data
    archive = zipfile.ZipFile(io.BytesIO(data))
    names = [name for name in archive.namelist() if name.lower().endswith(".icpreset")]
    return archive.read((names or archive.namelist())[0])


def _load_pickle(data):
    return _SafeUnpickler(io.BytesIO(data), encoding="latin1").load()


def read_values(data):
    """Bytes of an .icpreset file -> {address: value}. Raises ValueError if unreadable."""
    content = _unpack(data)
    # Three generations of files: obfuscated, only base64, plain pickle
    for decode in (_reveal, base64.b64decode, bytes):
        try:
            return _load_pickle(decode(content))
        except Exception:  # noqa: BLE001  damaged pickles raise anything, so try the next kind
            continue
    raise ValueError("nicht lesbar")


# ---------- Writing ----------


def _find_stored_values(pickled):
    """Yield (address, opcode, start, end) of every value. An address is four INT opcodes."""
    operations = list(pickletools.genops(pickled))
    numbers = []
    for i, (operation, argument, start) in enumerate(operations):
        if operation.name == "MARK":
            numbers = []
        elif operation.name == "INT" and len(numbers) < 4:
            numbers.append(argument)
        elif operation.name in ("FLOAT", "INT", "STRING", "UNICODE", "NONE") and len(numbers) == 4:
            yield tuple(numbers), operation.name, start, operations[i + 1][2]
            numbers = []


def _fixed_text(value):
    return str(value).encode("ascii", "replace").decode()[:_TEXT_SIZE].ljust(_TEXT_SIZE)


def _encode(address, opcode, value):
    if opcode == "STRING":
        return b"S" + repr(_fixed_text(value).replace("\\", "_")).encode() + b"\n"
    if opcode == "UNICODE":
        return b"V" + _fixed_text(value).replace("\\", "_").encode() + b"\n"
    if opcode == "FLOAT":
        return b"F" + repr(float(value)).encode() + b"\n"
    raise PresetError(f"Feld {address} lässt sich in dieser Datei nicht ändern")


def _replace_in_pickle(pickled, values):
    # From the end, so the positions stay valid. Some files hold a field twice: replace all.
    stored = sorted(_find_stored_values(pickled), key=lambda item: -item[2])
    for address, opcode, start, end in stored:
        if address in values:
            new = _encode(address, opcode, values[address])
            pickled = pickled[:start] + new + pickled[end:]
    return pickled


def _pack(content, name, like):
    """ZIP file with the same settings as the original, so that IntelliDrive accepts it."""
    result = io.BytesIO()
    info = zipfile.ZipInfo(name + ".icpreset")
    info.compress_type = like.compress_type
    info.create_system = like.create_system
    info.external_attr = like.external_attr
    with zipfile.ZipFile(result, "w", like.compress_type) as archive:
        archive.writestr(info, content)
    return result.getvalue()


def _check_result(data, original, values):
    written = read_values(data)
    for address, old_value in original.items():
        expected = values.get(tuple(address), old_value)
        if tuple(address) in values and isinstance(old_value, str):
            expected = _fixed_text(expected)
        if written[address] != expected:
            raise PresetError(f"Selbstprüfung der .icpreset fehlgeschlagen ({tuple(address)})")


def replace_values(template, values, name):
    """Copy of an .icpreset file with other values. Reading it back proves the rest unchanged."""
    archive = zipfile.ZipFile(io.BytesIO(template))
    (info,) = archive.infolist()
    try:
        pickled = _reveal(archive.read(info))
    except ValueError:
        pickled = base64.b64decode(archive.read(info))
    data = _pack(_hide(_replace_in_pickle(pickled, values)), name, info)
    _check_result(data, read_values(template), values)
    return data
