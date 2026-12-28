"""Windows Portable Devices USB transport. COM objects stay on the calling thread."""

from __future__ import annotations

import ctypes as c
import os
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID

PTR = c.c_void_p
TEXT = c.c_wchar_p
DWORD = c.c_uint32
GUID = c.c_ubyte * 16


def _guid(value):
    return GUID.from_buffer_copy(UUID(value).bytes_le)


class _Key(c.Structure):
    _fields_ = [("guid", GUID), ("pid", DWORD)]


def _key(group, pid):
    return _Key(_guid(group), pid)


_OBJECT = "ef6b490d-5cd8-437a-affc-da8b60ee4a3c"
_NAME = _key(_OBJECT, 4)
_FILENAME = _key(_OBJECT, 12)
_PARENT = _key(_OBJECT, 3)
_PERSISTENT_ID = _key(_OBJECT, 5)
_FORMAT = _key(_OBJECT, 6)
_TYPE = _key(_OBJECT, 7)
_SIZE = _key(_OBJECT, 11)
_CATEGORY = _key("8f052d93-abca-4fc5-a5ac-b01df4dbe598", 2)
_STORAGE_TYPE = _key("01a3057a-74d6-4e80-bea7-dc4c212ce50a", 2)
_FREE = _key("01a3057a-74d6-4e80-bea7-dc4c212ce50a", 5)
_CLIENT = _key("204d9f0c-2292-4080-9f42-40664e70f859", 2)
_ACCESS = _key("204d9f0c-2292-4080-9f42-40664e70f859", 9)
_FOLDER = "27e2e392-a111-48e0-ab0c-e17705a05f85"
_AUDIO = "4ad2c85e-5e2d-45e5-8864-4f229e3c6cf0"
_STORAGE = "23f05bbc-15de-4c2a-a55b-a9af5ce412ef"
_PROPERTIES_ONLY = "30010000-ae6c-4804-98ba-c57b46965fe7"
_MP3 = "30090000-ae6c-4804-98ba-c57b46965fe7"


def _method(obj, slot, result, *types):
    if not obj:
        raise OSError("Windows did not return a portable device interface.")
    table = c.cast(obj, c.POINTER(c.POINTER(PTR))).contents
    return c.WINFUNCTYPE(result, PTR, *types)(table[slot])


def _call(obj, slot, types, *args):
    return _method(obj, slot, c.HRESULT, *types)(obj, *args)


def _release(obj):
    if obj:
        _method(obj, 2, DWORD)(obj)


def _create(clsid, iid):
    obj = PTR()
    c.oledll.ole32.CoCreateInstance(
        c.byref(_guid(clsid)), None, 1, c.byref(_guid(iid)), c.byref(obj),
    )
    return obj


@contextmanager
def _apartment():
    if os.name != "nt":
        raise OSError("Android USB sending requires Windows.")
    result = c.windll.ole32.CoInitializeEx(None, 2)
    # Qt may already have initialized this thread in a different apartment.
    if result < 0 and result & 0xffffffff != 0x80010106:
        raise OSError(f"Could not initialize Windows Portable Devices ({result:#x}).")
    try:
        yield
    finally:
        if result >= 0:
            c.windll.ole32.CoUninitialize()


def _take_string(pointer):
    try:
        return c.wstring_at(pointer) if pointer else ""
    finally:
        if pointer:
            c.windll.ole32.CoTaskMemFree(pointer)


@contextmanager
def _owned(obj):
    try:
        yield obj
    finally:
        _release(obj)


@contextmanager
def _values():
    with _owned(_create("0c15d503-d017-47ce-9016-7b3f978721cc",
                        "6848f6f2-3155-4f86-b6f5-263eeeab3143")) as values:
        yield values


def _set_text(values, key, value):
    _call(values, 7, (PTR, TEXT), c.byref(key), value)


def _set_guid(values, key, value):
    _call(values, 27, (PTR, PTR), c.byref(key), c.byref(_guid(value)))


def _text(values, key):
    result = PTR()
    try:
        _call(values, 8, (PTR, PTR), c.byref(key), c.byref(result))
    except OSError:
        return ""
    return _take_string(result)


def _number(values, key, wide=False, optional=False):
    result = c.c_uint64() if wide else DWORD()
    try:
        _call(values, 14 if wide else 10, (PTR, PTR), c.byref(key), c.byref(result))
    except OSError:
        if optional:
            return None
        raise
    return result.value


def _matches_guid(values, key, value):
    result = GUID()
    try:
        _call(values, 28, (PTR, PTR), c.byref(key), c.byref(result))
    except OSError:
        return False
    return bytes(result) == bytes(_guid(value))


@dataclass(frozen=True)
class PortableDevice:
    name: str
    identifier: str


def discover_devices():
    """List USB MTP endpoints rather than drive-letter-backed media."""
    with _apartment(), _owned(_create("0af10cec-2ecd-4b92-9581-34f6ae0637f3",
                                     "a1567595-4c2f-4574-a6fa-ecef917b9a40")) as manager:
        count = DWORD()
        _call(manager, 3, (PTR, PTR), None, c.byref(count))
        if not count.value:
            return ()
        ids = (PTR * count.value)()
        try:
            _call(manager, 3, (PTR, PTR), ids, c.byref(count))
            devices = []
            for pointer in ids[:count.value]:
                if not pointer:
                    continue
                identifier = c.wstring_at(pointer)
                if not identifier.casefold().startswith(r"\\?\usb#"):
                    continue
                length = DWORD()
                _call(manager, 5, (TEXT, PTR, PTR), identifier, None, c.byref(length))
                name = c.create_unicode_buffer(max(1, length.value))
                _call(manager, 5, (TEXT, PTR, PTR), identifier, name, c.byref(length))
                devices.append(PortableDevice(name.value or "USB portable device", identifier))
            return tuple(devices)
        finally:
            for pointer in ids:
                if pointer:
                    c.windll.ole32.CoTaskMemFree(PTR(pointer))


@contextmanager
def open_device(identifier, *, write=False):
    with _apartment(), _owned(_create("728a21c5-3d9e-48d7-9810-864848f0f404",
                                     "625e2df8-6392-4cf0-9ad1-3cfa5f17775c")) as device:
        with _values() as client:
            _set_text(client, _CLIENT, "AbCS")
            _call(client, 9, (PTR, DWORD), c.byref(_ACCESS), 0xc0000000 if write else 0x80000000)
            _call(device, 3, (TEXT, PTR), identifier, client)
        try:
            content = PTR()
            _call(device, 5, (PTR,), c.byref(content))
            with _owned(content):
                props = PTR()
                _call(content, 4, (PTR,), c.byref(props))
                with _owned(props):
                    yield _Storage(content, props)
        finally:
            try:
                _call(device, 8, ())
            except OSError:
                pass


@dataclass(frozen=True)
class DeviceObject:
    identifier: str
    name: str
    folder: bool
    size: int | None
    persistent_id: str = ""


class _Storage:
    def __init__(self, content, properties):
        self.content = content
        self.properties = properties

    def _ids(self, parent):
        items = PTR()
        _call(self.content, 3, (DWORD, TEXT, PTR, PTR), 0, parent, None, c.byref(items))
        with _owned(items):
            while True:
                item = PTR()
                count = DWORD()
                _call(items, 3, (DWORD, PTR, PTR), 1, c.byref(item), c.byref(count))
                name = _take_string(item)
                if not count.value:
                    return
                yield name

    def _get(self, identifier):
        values = PTR()
        _call(self.properties, 5, (TEXT, PTR, PTR), identifier, None, c.byref(values))
        return _owned(values)

    def internal_storage(self):
        found = []
        for item in self._ids("DEVICE"):
            with self._get(item) as values:
                if _matches_guid(values, _CATEGORY, _STORAGE):
                    kind = _number(values, _STORAGE_TYPE, optional=True)
                    if kind in (None, 0, 3):
                        found.append((item, _number(values, _FREE, wide=True, optional=True)))
        if len(found) != 1:
            raise OSError("Could not identify internal storage. Unlock the phone and enable USB File Transfer.")
        return found[0]

    def children(self, parent):
        children = []
        for item in self._ids(parent):
            with self._get(item) as values:
                children.append(DeviceObject(
                    item, _text(values, _FILENAME) or _text(values, _NAME),
                    _matches_guid(values, _TYPE, _FOLDER),
                    _number(values, _SIZE, wide=True, optional=True),
                    _text(values, _PERSISTENT_ID),
                ))
        return children

    def create_folder(self, parent, name):
        with _values() as values:
            self._set_object(values, parent, name, _FOLDER, _PROPERTIES_ONLY)
            result = PTR()
            _call(self.content, 6, (PTR, PTR), values, c.byref(result))
            identifier = _take_string(result)
        if not identifier:
            raise OSError("Windows did not return the new folder identifier.")
        return identifier

    @staticmethod
    def _set_object(values, parent, name, kind, fmt):
        _set_text(values, _PARENT, parent)
        _set_text(values, _NAME, name)
        _set_text(values, _FILENAME, name)
        _set_guid(values, _TYPE, kind)
        _set_guid(values, _FORMAT, fmt)

    def write_track(self, parent, track, check_cancelled, progress):
        with _values() as values:
            self._set_object(values, parent, track.name, _AUDIO, _MP3)
            _call(values, 13, (PTR, c.c_uint64), c.byref(_SIZE), track.size)
            stream = PTR()
            preferred = DWORD()
            _call(self.content, 7, (PTR, PTR, PTR, PTR), values, c.byref(stream), c.byref(preferred), None)
        with _owned(stream), track.source.open("rb") as source:
            copied = 0
            chunk_size = min(preferred.value or 65536, 1024 * 1024)
            while chunk := source.read(chunk_size):
                check_cancelled()
                written = DWORD()
                _call(stream, 4, (c.c_char_p, DWORD, PTR), chunk, len(chunk), c.byref(written))
                if written.value != len(chunk):
                    raise OSError(f"Windows wrote only part of {track.name}.")
                copied += written.value
                progress(written.value)
            if copied != track.size:
                raise OSError(f"The source changed during transfer: {track.name}")
            check_cancelled()
            _call(stream, 8, (DWORD,), 0)

    def rename(self, identifier, name):
        with _values() as values:
            _set_text(values, _NAME, name)
            _set_text(values, _FILENAME, name)
            result = PTR()
            _call(self.properties, 6, (TEXT, PTR, PTR), identifier, values, c.byref(result))
            _release(result)

    def delete_tree(self, identifier):
        class PropVariant(c.Structure):
            _fields_ = [("type", c.c_ushort), ("reserved", c.c_ushort * 3),
                        ("text", TEXT), ("padding", PTR)]

        collection = _create("08a99e2f-6d6d-4b80-af5a-baf2bcbe4cb9",
                             "89b2e422-4f1b-4316-bcef-a44afea83eb3")
        with _owned(collection):
            # VT_LPWSTR. Add copies the variant before this call returns.
            value = PropVariant(type=31, text=identifier)
            _call(collection, 5, (PTR,), c.byref(value))
            results = PTR()
            result = _call(self.content, 8, (DWORD, PTR, PTR), 1, collection, c.byref(results))
            _release(results)
            if result != 0:
                raise OSError("The phone could not remove the incomplete transfer folder.")
