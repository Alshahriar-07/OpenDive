# M2 — Voice quality and Bangla validation

## Required modes
- Push-to-talk
- Opt-in continuous Live Mode with VAD, partial transcripts and visible mic indicator
- Text-only fallback

## STT
- Local Bangla + English baseline: Whisper. Benchmark the actual target Windows PC.
- Optional free-tier cloud STT adapters are allowed. Verify current provider limits at implementation time; do not promise unlimited free access.
- No Gemini dependency requirement.
- Store no audio by default.

## Bangla sample test set
Create a user-provided, consented test pack of at least 30 Bangla utterances, ideally 50–100, covering:
- standard Bangla
- colloquial Dhaka/Mymensingh speech
- Bangla-English code-switching
- app names, technical terms and numbers
- short commands and longer natural requests
- noisy-room and normal-room samples

Do not fabricate recordings or ground-truth transcripts. Provide a simple tool for the user to add recordings and correct transcripts. Keep samples local and exclude them from telemetry.

## Metrics and initial acceptance thresholds
- Compute Word Error Rate (WER) using a documented Bangla normalization policy.
- Initial target: median WER ≤ 20% on the user's clean-speech set and ≤ 30% on the noisy set. Report the actual score and per-sample errors; do not hide failures behind averages.
- Also report command intent accuracy separately; target ≥ 90% on the defined command set.
- Measure time-to-first-partial and final transcript latency.

## TTS
Do not assume local Bangla TTS exists or works. During M2, survey and test maintained local engines/models for Bangla support, license, Windows compatibility, intelligibility and latency. Record evidence and a short listening evaluation.
- If no acceptable local Bangla TTS is verified, label it unsupported/experimental and offer a compatible free-tier cloud TTS option if available.
- English local TTS may be offered independently.
- TTS must support interruption/barge-in.

## Stop condition
Do not call voice "working" until the test pack, WER report, command accuracy and TTS capability report exist.
