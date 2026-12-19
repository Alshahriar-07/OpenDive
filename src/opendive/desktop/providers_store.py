"""Saved provider library (v1.2): multiple AI providers, custom endpoints and
routing order, with keys kept in the Windows DPAPI SecretStore.

The library file holds only metadata (vendor, model, base URL, which SecretStore
account holds the key). Raw keys never appear in this file, in its API or in logs.
"""

from __future__ import annotations

import json
import secrets as _secrets
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import providers as _prov
from .paths import app_dir, atomic_write


@dataclass
class Entry:
    id: str
    vendor: str  # built-in provider id (or "openai-compatible" for custom endpoints)
    name: str
    model: str = ""
    base_url: str = ""
    key_env: str = ""  # SecretStore account name; never the key itself
    org: str = ""
    project: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    auth: str = "bearer"  # bearer | x-api-key | query | none
    enabled: bool = True
    custom: bool = False
    health: dict[str, Any] = field(default_factory=dict)

    def public(self, secret_store=None) -> dict[str, Any]:
        row = asdict(self)
        row["key_saved"] = bool(self.key_env and secret_store is not None and secret_store.has(self.key_env))
        return row


class ProviderLibrary:
    """Ordered saved providers: the first enabled entry is the Primary, the
    rest are fallbacks in order."""

    def __init__(self, path: Path | None = None, secret_store=None) -> None:
        self.path = path or (app_dir() / "providers.json")
        self.secrets = secret_store
        self.entries: list[Entry] = []
        self.auto_fallback: bool = True
        self.cooldown_s: int = 15
        self._loaded = False

    # -------------------------------------------------------------- storage
    def load(self) -> list[Entry]:
        if self._loaded:
            return self.entries
        self._loaded = True
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, ValueError):
            raw = {}
        if isinstance(raw, dict):
            self.auto_fallback = bool(raw.get("auto_fallback", True))
            try:
                self.cooldown_s = max(5, min(3600, int(raw.get("cooldown_s", 15))))
            except (TypeError, ValueError):
                self.cooldown_s = 15
            out: list[Entry] = []
            for row in raw.get("entries") or []:
                if not isinstance(row, dict) or not row.get("id") or not row.get("vendor"):
                    continue
                try:
                    out.append(Entry(
                        id=str(row["id"]), vendor=str(row["vendor"]), name=str(row.get("name") or row["vendor"]),
                        model=str(row.get("model") or ""), base_url=str(row.get("base_url") or ""),
                        key_env=str(row.get("key_env") or ""), org=str(row.get("org") or ""),
                        project=str(row.get("project") or ""),
                        headers={str(k): str(v) for k, v in (row.get("headers") or {}).items()},
                        auth=str(row.get("auth") or "bearer"), enabled=bool(row.get("enabled", True)),
                        custom=bool(row.get("custom", False)),
                        health=dict(row.get("health") or {}),
                    ))
                except Exception:
                    continue
            self.entries = out
        return self.entries

    def save(self) -> None:
        data = {
            "version": 2,
            "auto_fallback": self.auto_fallback,
            "cooldown_s": self.cooldown_s,
            "entries": [asdict(e) for e in self.entries],
        }
        atomic_write(self.path, json.dumps(data, indent=2, sort_keys=True))

    def migrate(self, settings: dict[str, Any]) -> Entry | None:
        """When the library is empty, seed it from the existing single-provider
        settings so upgrades keep working without a new setup step."""
        self.load()
        if self.entries:
            return None
        vendor = str(settings.get("provider") or "")
        if not vendor or vendor not in _prov.BY_ID or vendor == "fake":
            return None  # the scripted demo is not a saved real provider
        model = str(settings.get("model") or "")
        base = str((settings.get("base_urls") or {}).get(vendor) or "")
        key_env = _prov.key_env(vendor) or ""
        entry = Entry(
            id=f"{vendor}-primary", vendor=vendor, name=_prov.BY_ID[vendor].name, model=model,
            base_url=base, key_env=key_env,
        )
        self.entries = [entry]
        self.save()
        return entry

    # ------------------------------------------------------------ selection
    def primary(self) -> Entry | None:
        self.load()
        for e in self.entries:
            if e.enabled:
                return e
        return None

    def ordered(self) -> list[Entry]:
        self.load()
        return [e for e in self.entries]

    def enabled(self) -> list[Entry]:
        return [e for e in self.entries if e.enabled]

    def get(self, entry_id: str) -> Entry | None:
        return next((e for e in self.entries if e.id == entry_id), None)

    # ----------------------------------------------------------------- CRUD
    def add(self, data: dict[str, Any], *, vendor: str, custom: bool) -> Entry:
        self.load()
        base = str(data.get("base_url") or "").strip().rstrip("/")
        model = str(data.get("model") or "").strip()
        name = str(data.get("name") or "").strip() or (_prov.BY_ID.get(vendor).name if vendor in _prov.BY_ID else "Custom provider")
        if custom:
            if not base:
                raise ValueError("a custom provider needs an API base URL")
            err = _prov.validate_url(base)
            if err:
                raise ValueError(err)
            if not model:
                raise ValueError("a custom provider needs a model id")
        vendor = "openai-compatible" if custom else vendor
        if vendor not in _prov.BY_ID:
            raise ValueError("unknown provider type")
        eid = f"p_{uuid.uuid4().hex[:8]}"
        key_env = str(data.get("key_env") or "").strip()
        if not key_env:
            key_env = f"PROVIDER_{eid}_API_KEY" if custom else (_prov.key_env(vendor) or "")
        entry = Entry(
            id=eid, vendor=vendor, name=name[:80], model=model, base_url=base, key_env=key_env,
            org=str(data.get("org") or "").strip(), project=str(data.get("project") or "").strip(),
            headers=_clean_headers(data.get("headers")),
            auth=str(data.get("auth") or ("bearer" if custom else "bearer"))[:20],
            enabled=bool(data.get("enabled", True)), custom=custom,
        )
        self.entries.append(entry)
        self.save()
        return entry

    def update(self, entry_id: str, changes: dict[str, Any]) -> Entry:
        self.load()
        entry = self.get(entry_id)
        if entry is None:
            raise ValueError("provider not found")
        if "name" in changes and str(changes["name"]).strip():
            entry.name = str(changes["name"]).strip()[:80]
        if "model" in changes:
            entry.model = str(changes["model"] or "").strip()
        if "base_url" in changes:
            base = str(changes["base_url"] or "").strip().rstrip("/")
            if base:
                err = _prov.validate_url(base)
                if err:
                    raise ValueError(err)
            entry.base_url = base
        if "org" in changes:
            entry.org = str(changes["org"] or "").strip()
        if "project" in changes:
            entry.project = str(changes["project"] or "").strip()
        if "headers" in changes:
            entry.headers = _clean_headers(changes["headers"])
        if "auth" in changes and str(changes["auth"] or "").strip():
            entry.auth = str(changes["auth"]).strip()[:20]
        if "enabled" in changes:
            entry.enabled = bool(changes["enabled"])
        if entry.custom and (not entry.base_url or not entry.model):
            raise ValueError("a custom provider needs an API base URL and a model id")
        self.save()
        return entry

    def delete(self, entry_id: str) -> bool:
        self.load()
        entry = self.get(entry_id)
        if entry is None:
            return False
        self.entries = [e for e in self.entries if e.id != entry_id]
        if entry.key_env and entry.key_env.startswith("PROVIDER_") and self.secrets is not None:
            try:
                self.secrets.delete(entry.key_env)
            except Exception:
                pass
        self.save()
        return True

    def move(self, entry_id: str, delta: int) -> bool:
        self.load()
        idx = next((i for i, e in enumerate(self.entries) if e.id == entry_id), None)
        if idx is None:
            return False
        new = max(0, min(len(self.entries) - 1, idx + (1 if delta > 0 else -1)))
        if new == idx:
            return False
        e = self.entries.pop(idx)
        self.entries.insert(new, e)
        self.save()
        return True

    def set_primary(self, entry_id: str) -> Entry:
        self.load()
        entry = self.get(entry_id)
        if entry is None:
            raise ValueError("provider not found")
        self.entries = [e for e in self.entries if e.id != entry_id]
        self.entries.insert(0, entry)
        entry.enabled = True
        self.save()
        return entry

    # ---------------------------------------------------------------- keys
    def save_key(self, entry_id: str, value: str) -> Entry:
        self.load()
        entry = self.get(entry_id)
        if entry is None:
            raise ValueError("provider not found")
        if self.secrets is None:
            raise ValueError("secure key storage is not available")
        if not entry.key_env:
            entry.key_env = f"PROVIDER_{entry.id}_API_KEY"
            self.save()
        self.secrets.set(entry.key_env, value)
        return entry

    def key_for(self, entry: Entry) -> str | None:
        if self.secrets is None or not entry.key_env:
            return None
        try:
            return self.secrets.get(entry.key_env)
        except Exception:
            return None

    def public_state(self) -> dict[str, Any]:
        self.load()
        return {
            "entries": [e.public(self.secrets) for e in self.entries],
            "auto_fallback": self.auto_fallback,
            "cooldown_s": self.cooldown_s,
        }


def _clean_headers(value: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    if isinstance(value, str):
        rows = value.splitlines()
    elif isinstance(value, dict):
        rows = [f"{k}: {v}" for k, v in value.items()]
    elif isinstance(value, list):
        rows = [str(x) for x in value]
    else:
        rows = []
    for line in rows:
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k, v = k.strip(), v.strip()
        if not k or not v:
            continue
        if k.lower() in {"host", "content-length", "connection"}:
            continue
        out[k[:80]] = v[:400]
    return out
