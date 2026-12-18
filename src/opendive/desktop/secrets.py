"""API key storage protected by Windows DPAPI.

Keys are encrypted with CryptProtectData bound to the current Windows user
(the same protection Windows uses for saved credentials) and kept in
%APPDATA%\\Opendive\\secrets.dat. The UI can ask whether a key is saved,
never for its value. Only the brain child process receives keys, as
environment variables of that one process.
"""

from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

from .paths import app_dir, atomic_write

# Additional entropy: another program running as the same user cannot decrypt
# the blobs without knowing this application string.
_ENTROPY = b"OpendiveDesktop/v1"


class SecretError(RuntimeError):
    pass


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB),
        wintypes.LPCWSTR,
        ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DATA_BLOB),
    ]
    _crypt32.CryptProtectData.restype = wintypes.BOOL
    _crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB),
        ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DATA_BLOB),
    ]
    _crypt32.CryptUnprotectData.restype = wintypes.BOOL
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _kernel32.LocalFree.restype = ctypes.c_void_p

    def _blob(data: bytes) -> tuple[_DATA_BLOB, ctypes.Array]:
        buf = ctypes.create_string_buffer(data, len(data))
        return _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf

    def _dpapi(data: bytes, protect: bool) -> bytes:
        blob_in, _keep = _blob(data)
        entropy, _keep_ent = _blob(_ENTROPY)
        out = _DATA_BLOB()
        CRYPTPROTECT_UI_FORBIDDEN = 0x1
        if protect:
            ok = _crypt32.CryptProtectData(
                ctypes.byref(blob_in), "Opendive API key", ctypes.byref(entropy), None, None,
                CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out),
            )
        else:
            ok = _crypt32.CryptUnprotectData(
                ctypes.byref(blob_in), None, ctypes.byref(entropy), None, None,
                CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out),
            )
        if not ok:
            raise SecretError(f"DPAPI failed (Windows error {ctypes.get_last_error()})")
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            _kernel32.LocalFree(out.pbData)

else:  # pragma: no cover - the desktop app runs on Windows

    def _dpapi(data: bytes, protect: bool) -> bytes:
        raise SecretError("secure key storage requires Windows DPAPI")


class SecretStore:
    """Dictionary of key account name -> secret, encrypted at rest."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (app_dir() / "secrets.dat")
        self._cache: dict[str, str] | None = None

    def _load(self) -> dict[str, str]:
        if self._cache is not None:
            return self._cache
        out: dict[str, str] = {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raw = {}
        except (OSError, ValueError):
            raw = {}  # unreadable store: keep going; saving rewrites it
        if isinstance(raw, dict):
            for name, blob in raw.items():
                if not isinstance(name, str) or not isinstance(blob, str):
                    continue
                try:
                    out[name] = _dpapi(base64.b64decode(blob), False).decode("utf-8")
                except (SecretError, ValueError, UnicodeDecodeError):
                    continue
        self._cache = out
        return out

    def _save(self, data: dict[str, str]) -> None:
        blobs = {name: base64.b64encode(_dpapi(value.encode("utf-8"), True)).decode("ascii") for name, value in data.items()}
        atomic_write(self.path, json.dumps(blobs, indent=2, sort_keys=True))
        self._cache = data

    def has(self, name: str) -> bool:
        return bool(self._load().get(name))

    def get(self, name: str) -> str | None:
        value = self._load().get(name)
        return value if value else None

    def set(self, name: str, value: str) -> None:
        value = value.strip()
        data = dict(self._load())
        if not value:
            data.pop(name, None)
        else:
            data[name] = value
        self._save(data)

    def delete(self, name: str) -> bool:
        data = dict(self._load())
        if name not in data:
            return False
        del data[name]
        self._save(data)
        return True

    def names(self) -> list[str]:
        """Account names that hold a key. Never the values."""
        return sorted(self._load())

    def keys(self, accounts: list[str] | None = None) -> dict[str, str]:
        data = self._load()
        names = data.keys() if accounts is None else accounts
        return {name: data[name] for name in names if data.get(name)}
