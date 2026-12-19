"""Local wake-word listener (v2.0): "Opendive", "Open Drive", "Open Dive".

Offline only: the Vosk small English model with the keyword grammar
["open drive", "open dive", "[unk]"]. A detection needs the whole utterance to
be one wake phrase (no [unk] tokens) and the mean word confidence to reach the
threshold. The microphone is released while Live Voice Mode owns it.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import tempfile
import threading
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable, Mapping

log = logging.getLogger("opendive.desktop.wakeword")

RATE = 16000
BLOCK = 4000  # 0.25 s at 16 kHz
GRAMMAR = ["open drive", "open dive", "[unk]"]
# Normalised (letters only) whole utterances that count as the wake word.
WAKE_WORDS = {"opendive", "opendrive"}
DEFAULT_THRESHOLD = 0.65
DEBOUNCE_S = 1.2

MODEL_NAME = "vosk-model-small-en-us-0.15"
MODEL_URL = "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip"
MODEL_SHA256 = "30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498"


def normalize_text(text: str) -> str:
    return "".join(ch for ch in str(text or "").lower() if ch.isalpha())


def parse_wake(payload: Mapping[str, Any], threshold: float = DEFAULT_THRESHOLD) -> float | None:
    """Return the confidence when a Vosk result is a whole wake phrase.

    Anything else ([unk], extra words, another phrase, low confidence) returns
    None. Background speech never matches partly.
    """
    text = str(payload.get("text") or "").strip().lower()
    if not text or "[unk]" in text:
        return None
    if normalize_text(text) not in WAKE_WORDS:
        return None
    words = payload.get("result") or []
    confs: list[float] = []
    for w in words:
        if not isinstance(w, Mapping):
            continue
        try:
            confs.append(float(w.get("conf", 0.0)))
        except (TypeError, ValueError):
            confs.append(0.0)
    conf = (sum(confs) / len(confs)) if confs else 1.0
    if conf < float(threshold):
        return None
    return conf


def model_dir(base: Path | None = None) -> Path:
    from .paths import app_dir

    root = base or (app_dir() / "models")
    return root / MODEL_NAME


def model_ready(path: Path) -> bool:
    return (path / "am" / "final.mdl").is_file() or (path / "conf" / "model.conf").is_file() or (path / "conf").is_dir()


def ensure_model(base: Path | None = None, on_status: Callable[[str], None] | None = None, timeout: float = 300.0) -> Path:
    """Locate the model, or download and verify it once into the app folder."""
    target = model_dir(base)
    if model_ready(target):
        return target
    # A model shipped next to a checkout or inside the bundle may be used as-is.
    env = os.environ.get("OPENDIVE_WAKE_MODEL")
    if env and Path(env).is_dir() and model_ready(Path(env)):
        return Path(env)
    root = target.parent
    root.mkdir(parents=True, exist_ok=True)
    archive = root / (MODEL_NAME + ".zip")
    if not archive.is_file():
        if on_status:
            on_status("Downloading wake-word model…")
        tmp = root / (MODEL_NAME + ".part")
        with urllib.request.urlopen(MODEL_URL, timeout=timeout) as resp, open(tmp, "wb") as fh:  # noqa: S310
            shutil.copyfileobj(resp, fh)
        tmp.replace(archive)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if digest.lower() != MODEL_SHA256:
        archive.unlink(missing_ok=True)
        raise RuntimeError(f"wake-word model hash mismatch: {digest}")
    if on_status:
        on_status("Unpacking wake-word model…")
    with tempfile.TemporaryDirectory(dir=root) as tmpdir:
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(tmpdir)
        extracted = Path(tmpdir) / MODEL_NAME
        if not extracted.is_dir():
            # Some archives nest one folder deeper.
            inner = [p for p in Path(tmpdir).iterdir() if p.is_dir()]
            extracted = inner[0] if inner else extracted
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(extracted, target)
    return target


class WakeWord:
    """Background listener thread. `pause()` releases the microphone."""

    def __init__(
        self,
        *,
        on_detect: Callable[[str, float], None],
        on_error: Callable[[str], None] | None = None,
        on_status: Callable[[str], None] | None = None,
        threshold: float = DEFAULT_THRESHOLD,
        model_path: str | Path | None = None,
        device: int | None = None,
        factory: Callable[..., Any] | None = None,
    ) -> None:
        self.on_detect = on_detect
        self.on_error = on_error or (lambda msg: log.warning("%s", msg))
        self.on_status = on_status or (lambda msg: None)
        self.threshold = float(threshold)
        self.model_path = Path(model_path) if model_path else None
        self.device = device
        self._factory = factory  # tests inject a fake KaldiRecognizer factory
        self.active = False
        self._paused = False
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self.detections = 0

    @property
    def paused(self) -> bool:
        return self._paused

    def _fail(self, message: str) -> None:
        try:
            self.on_error(message)
        except Exception:
            log.exception("wake word error callback failed")

    def start(self) -> bool:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return True
            self._stop.clear()
            self._paused = False
            self._thread = threading.Thread(target=self._run, name="opendive-wakeword", daemon=True)
            self._thread.start()
            self.active = True
            return True

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        self._thread = None
        self.active = False

    def pause(self) -> None:
        """Release the microphone (Live Voice Mode took it)."""
        self._paused = True

    def resume(self) -> None:
        """Take the microphone back (Live ended)."""
        self._paused = False

    def _resolve_model(self) -> Path:
        if self.model_path and model_ready(self.model_path):
            return self.model_path
        return ensure_model(on_status=self.on_status)

    def _run(self) -> None:
        try:
            import sounddevice as sd
            import vosk
        except Exception as exc:  # pragma: no cover - depends on installed packages
            self._fail(f"Wake word needs vosk and sounddevice: {exc}")
            self.active = False
            return
        try:
            path = self._resolve_model()
            model = vosk.Model(str(path))
        except Exception as exc:
            self._fail(f"Wake word model could not start: {exc}")
            self.active = False
            return
        grammar = json.dumps(GRAMMAR)
        recognizer_factory = self._factory or (lambda m: vosk.KaldiRecognizer(m, RATE, grammar))
        while not self._stop.is_set():
            if self._paused:
                time.sleep(0.1)
                continue
            try:
                rec = recognizer_factory(model)
                try:
                    rec.SetWords(True)
                except Exception:
                    pass
                last_hit = 0.0
                with sd.RawInputStream(
                    samplerate=RATE, blocksize=BLOCK, dtype="int16", channels=1, device=self.device
                ) as stream:
                    while not self._stop.is_set() and not self._paused:
                        data, _overflow = stream.read(BLOCK)
                        if not data:
                            continue
                        try:
                            accepted = rec.AcceptWaveform(bytes(data))
                        except Exception:
                            accepted = False
                        if not accepted:
                            continue
                        payload = json.loads(rec.Result())
                        conf = parse_wake(payload, self.threshold)
                        now = time.monotonic()
                        if conf is not None and (now - last_hit) >= DEBOUNCE_S:
                            last_hit = now
                            self.detections += 1
                            try:
                                self.on_detect(str(payload.get("text") or ""), conf)
                            except Exception:
                                log.exception("wake word detect callback failed")
            except Exception as exc:
                if self._stop.is_set():
                    break
                self._fail(f"Wake word microphone error: {exc}")
                time.sleep(1.5)
        self.active = False
