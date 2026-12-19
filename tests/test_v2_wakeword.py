"""v2.0 wake word: local Vosk grammar matching, no partial or background hits."""

from __future__ import annotations

import json
import sys
import time
import types

from opendive.desktop.wakeword import (
    DEBOUNCE_S,
    GRAMMAR,
    WakeWord,
    normalize_text,
    parse_wake,
)


def payload(text, conf=1.0):
    words = [{"word": w, "conf": conf} for w in text.split()]
    return {"text": text, "result": words}


def test_grammar_matches_the_agreed_phrases():
    assert GRAMMAR == ["open drive", "open dive", "[unk]"]


def test_both_wake_phrases_are_accepted():
    assert parse_wake(payload("open drive")) == 1.0
    assert parse_wake(payload("open dive")) == 1.0
    # "opendive" as one token (out-of-vocabulary alias)
    assert parse_wake({"text": "opendive", "result": [{"word": "opendive", "conf": 0.9}]}) == 0.9


def test_unknown_and_partial_speech_is_rejected():
    for text in ("", "[unk]", "open [unk]", "open the door", "open file", "open drive folder",
                 "[unk] open drive", "open dive bar", "hey open drive", "drive", "open", "open dry"):
        assert parse_wake(payload(text)) is None, text


def test_confidence_threshold_is_enforced():
    low = payload("open drive", conf=0.4)
    high = payload("open drive", conf=0.8)
    assert parse_wake(low, threshold=0.65) is None
    assert parse_wake(high, threshold=0.65) == 0.8
    assert parse_wake(low, threshold=0.3) == 0.4


def test_normalize_text_drops_punctuation():
    assert normalize_text("Open Drive.") == "opendrive"
    assert normalize_text("open, dive!") == "opendive"
    assert normalize_text("OpenDive") == "opendive"


def test_debounce_is_defined():
    assert 0.5 <= DEBOUNCE_S <= 3.0


def test_listener_detects_with_injected_audio(monkeypatch, tmp_path):
    model = tmp_path / "model"
    (model / "am").mkdir(parents=True)
    (model / "am" / "final.mdl").write_bytes(b"x")

    calls = []

    class FakeRec:
        def SetWords(self, _v):
            pass

        def AcceptWaveform(self, data):
            return True

        def Result(self):
            return json.dumps({"text": "open drive", "result": [
                {"word": "open", "conf": 1.0}, {"word": "drive", "conf": 1.0}]})

    class FakeStream:
        def __init__(self, *a, **k):
            self.n = 0

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n):
            self.n += 1
            if self.n > 5:
                time.sleep(0.01)
            return b"\x00\x00" * 4000, False

    fake_sd = types.SimpleNamespace(RawInputStream=FakeStream)
    fake_vosk = types.SimpleNamespace(Model=lambda p: object(), KaldiRecognizer=lambda m, r, g: FakeRec())
    monkeypatch.setitem(sys.modules, "sounddevice", fake_sd)
    monkeypatch.setitem(sys.modules, "vosk", fake_vosk)

    def on_detect(text, conf):
        calls.append((text, conf))
        wake.stop()

    wake = WakeWord(on_detect=on_detect, model_path=model, threshold=0.65)
    wake.start()
    deadline = time.time() + 5
    while wake._thread is not None and wake._thread.is_alive() and time.time() < deadline:
        time.sleep(0.02)
    wake.stop()
    assert calls and calls[0][0] == "open drive" and calls[0][1] == 1.0


def test_pause_and_resume_flags():
    wake = WakeWord(on_detect=lambda *_: None)
    assert wake.paused is False
    wake.pause()
    assert wake.paused is True
    wake.resume()
    assert wake.paused is False
