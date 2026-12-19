"""Measure wake-word false-accept/miss rates and idle CPU (v2.0).

Usage:
    python scripts/wake_measure.py --model PATH --samples DIR [--seconds 20]

Accuracy: replays WAV samples through the same chunking, grammar and
parse_wake() rule used by the listener (1 s of trailing silence appended so
the recognizer finalises the phrase). Reports hits at the default threshold
0.65 plus a sweep.

Idle CPU: process CPU time / wall time over --seconds for
  before: a background poll thread sleeping 0.1 s per iteration (no listener)
  after:  the real WakeWord listener running on the default microphone
"""

from __future__ import annotations

import argparse
import array
import json
import pathlib
import sys
import threading
import time
import wave

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from opendive.desktop.wakeword import BLOCK, GRAMMAR, RATE, WakeWord, parse_wake  # noqa: E402


def read_wav_16k(path: pathlib.Path) -> bytes:
    with wave.open(str(path), "rb") as w:
        ch, rate, n = w.getnchannels(), w.getframerate(), w.getnframes()
        data = w.readframes(n)
    a = array.array("h")
    a.frombytes(data)
    if ch > 1:
        a = array.array("h", [a[i] for i in range(0, len(a), ch)])
    if rate != RATE:
        ratio = rate / float(RATE)
        a = array.array("h", [a[min(len(a) - 1, int(i * ratio))] for i in range(int(len(a) / ratio))])
    return a.tobytes()


def evaluate_samples(model, samples: pathlib.Path, thresholds: list[float]) -> dict:
    import vosk

    grammar = json.dumps(GRAMMAR)
    results = []
    for path in sorted(samples.glob("*.wav")):
        rec = vosk.KaldiRecognizer(model, RATE, grammar)
        rec.SetWords(True)
        pcm = read_wav_16k(path) + b"\x00\x00" * RATE * 2  # 2 s trailing silence
        payload = {"text": "", "result": []}
        for i in range(0, len(pcm), BLOCK):
            chunk = pcm[i:i + BLOCK]
            if not chunk:
                continue
            if rec.AcceptWaveform(chunk):
                payload = json.loads(rec.Result())
                if str(payload.get("text") or "").strip():
                    break
        if not str(payload.get("text") or "").strip():
            payload = json.loads(rec.FinalResult())
        confs = [w.get("conf", 0.0) for w in payload.get("result") or []]
        results.append({
            "sample": path.name,
            "expected": path.name.startswith("pos"),
            "text": payload.get("text", ""),
            "conf": round(sum(confs) / len(confs), 3) if confs else 0.0,
        })
    pos = [r for r in results if r["expected"]]
    neg = [r for r in results if not r["expected"]]
    sweep = {}
    for t in thresholds:
        hits = [r for r in pos if parse_wake({"text": r["text"], "result": [{"conf": r["conf"]}]}, t) is not None]
        fas = [r for r in neg if parse_wake({"text": r["text"], "result": [{"conf": r["conf"]}]}, t) is not None]
        sweep[str(t)] = {
            "detected": len(hits),
            "missed": len(pos) - len(hits),
            "false_accepts": len(fas),
            "miss_rate": round((len(pos) - len(hits)) / max(1, len(pos)), 4),
            "false_accept_rate": round(len(fas) / max(1, len(neg)), 4),
            "false_accept_samples": [r["sample"] for r in fas],
            "missed_samples": [r["sample"] for r in pos if r not in hits],
        }
    return {
        "samples": {"positive": len(pos), "negative": len(neg), "total": len(results)},
        "positive_texts": [r["text"] for r in pos],
        "negative_texts": [r["text"] for r in neg],
        "sweep": sweep,
    }


def measure_cpu(seconds: float, mode: str, model_path: pathlib.Path) -> dict:
    stop = threading.Event()
    detections: list[tuple[str, float]] = []
    errors: list[str] = []
    wake = None
    if mode == "before":
        def loop():
            while not stop.is_set():
                stop.wait(0.1)
        th = threading.Thread(target=loop, daemon=True)
    else:
        wake = WakeWord(
            on_detect=lambda t, c: detections.append((t, c)),
            on_error=lambda m: errors.append(m),
            threshold=0.65,
            model_path=model_path,
        )
        th = None
    if wake is not None:
        wake.start()
    else:
        th.start()
    time.sleep(1.0)  # warm-up: model load / stream open
    cpu0, wall0 = time.process_time(), time.monotonic()
    time.sleep(seconds)
    cpu1, wall1 = time.process_time(), time.monotonic()
    stop.set()
    if wake is not None:
        active = wake.active
        wake.stop()
    else:
        active = False
    cpu_pct = (cpu1 - cpu0) / max(1e-6, wall1 - wall0) * 100.0
    return {
        "mode": mode,
        "seconds": round(wall1 - wall0, 2),
        "cpu_seconds": round(cpu1 - cpu0, 3),
        "cpu_percent": round(cpu_pct, 2),
        "listener_active": bool(active),
        "idle_detections": detections,
        "errors": errors,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--samples", required=True)
    ap.add_argument("--seconds", type=float, default=15.0)
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    import vosk

    model = vosk.Model(args.model)
    report = {
        "grammar": GRAMMAR,
        "threshold": 0.65,
        "accuracy": evaluate_samples(model, pathlib.Path(args.samples), [0.3, 0.5, 0.65, 0.8]),
        "cpu_before": measure_cpu(args.seconds, "before", pathlib.Path(args.model)),
        "cpu_after": measure_cpu(args.seconds, "after", pathlib.Path(args.model)),
    }
    text = json.dumps(report, indent=2)
    print(text)
    if args.out:
        pathlib.Path(args.out).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
