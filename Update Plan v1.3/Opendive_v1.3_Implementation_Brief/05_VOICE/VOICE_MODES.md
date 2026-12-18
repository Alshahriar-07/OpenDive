# Voice: free cloud options + local Whisper

Do not force offline-only and do not require Gemini. "No paid API" is not the same as "no cloud API".

## Modes
1. Push-to-talk: explicit press/hold or toggle.
2. Live mode: continuous listening only while the user explicitly enables it; clear microphone indicator and one-click stop.
3. Text-only mode.

## STT
- Bangla + English local STT: Whisper is the required local baseline. Benchmark `whisper.cpp` and/or `faster-whisper` on the actual supported Windows hardware.
- Local offline mode must work without network once models are installed.
- Include free-tier cloud STT adapters as optional providers. Verify current free-tier limits before shipping; never promise unlimited free usage.
- For live mode, use VAD, short audio chunks, partial transcripts, endpointing, and a bounded queue. Push-to-talk and continuous live mode are separate behaviors; do not claim upstream Freefall offline push-to-talk is continuous.

## TTS
- Provide local TTS and optional free-tier cloud TTS adapters.
- Make engine selection visible and testable.
- Support interruption/barge-in: when the user speaks during playback, stop or pause TTS and process the new input.
- Keep the selected voice/engine loaded when practical.

## UX and privacy
- Microphone off by default after app launch.
- Live mode requires explicit activation and remains visibly active.
- No audio saved by default. If temporary buffering is required, keep it in memory and clear it after processing.
- Provide a microphone permission screen and a live transcript preview.
- Never silently activate the microphone at startup or during installation.

## Performance targets
Measure on the actual target PC; do not fabricate. Record first partial transcript, final transcript, STT real-time factor, TTS first-audio latency, and interruption latency. Optimize after baseline measurements.
