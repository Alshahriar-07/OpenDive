# Offline Voice Design — No Cloud API Required

## Goal

Provide continuous, low-latency voice input and local speech output without requiring Gemini, Groq, Deepgram or any other cloud API.

A local model/runtime is still required for speech recognition and synthesis. “No API” means the audio processing runs on the user's PC.

## Recommended pipeline

Microphone
  → Windows audio capture
  → Voice Activity Detection (VAD)
  → Local streaming/chunked STT
  → Partial transcript UI
  → Endpointing / final transcript
  → Agent input
  → Local or configured LLM
  → Local TTS
  → Audio playback

Barge-in path:
Microphone/VAD detects new user speech while TTS is playing
  → stop or duck current playback
  → prioritize new speech
  → continue the same conversation session.

## Candidate local components

Treat these as candidates to benchmark, not as pre-approved dependencies:

- STT: whisper.cpp, faster-whisper, or another actively maintained local speech-recognition runtime.
- VAD: Silero VAD or WebRTC VAD.
- TTS: Piper or another maintained offline TTS engine with a suitable license and voice quality.
- Audio capture/playback: a stable Windows-compatible audio layer supported by the existing application stack.

Before choosing, verify:
- Current maintenance status.
- Windows x64 support.
- License and redistribution terms.
- Model/voice download terms.
- CPU/GPU support and runtime dependencies.
- Language coverage, especially Bangla and English.
- Memory use and latency on the target PC.

## Hardware-aware default for this project

The known development PC class is an Intel i5-9400F, 16 GB RAM and Radeon RX 580 8 GB. Do not assume CUDA support. Benchmark CPU inference first; test Vulkan/DirectML only if the selected runtime supports it reliably. Avoid a design that silently falls back to an unexpectedly heavy GPU/CPU workload.

## Latency strategy

“Instant” cannot be guaranteed. Optimize perceived responsiveness:

1. Keep the microphone stream open while Live Mode is active.
2. Use VAD to avoid running STT on silence.
3. Process short overlapping audio chunks where the STT engine supports it.
4. Show partial transcript as soon as reliable partial output is available.
5. Use endpointing to decide when the user finished a phrase.
6. Start agent processing after a stable final segment; do not wait for an unnecessarily long silence.
7. Keep models loaded in memory during an active voice session when resources permit.
8. Use a small/quantized model by default and allow a higher-accuracy model as an option.
9. Cache model files locally and verify checksums.
10. Measure first-token transcript latency, final transcript latency, CPU/RAM use and dropped audio.

## Continuous-listening behavior

- User explicitly starts Live Mode.
- Show a persistent, unmistakable microphone-active indicator.
- User can stop instantly with one control or configured hotkey.
- Handle microphone removal, permission denial and device switching.
- Do not auto-start listening after reboot or installation without explicit opt-in.
- Do not save raw audio by default.
- Provide a configurable wake phrase only if a reliable, privacy-preserving local wake-word engine is implemented; otherwise do not claim wake-word support.

## Language support

Bangla and English must be tested separately. Do not advertise Bangla support based only on a model's language list. Test real Bangla speech, code-switching, names, numbers and noisy-room samples with consent.

## Acceptance tests

- Works with internet disconnected after model assets are installed.
- No cloud endpoint is contacted by the voice pipeline.
- Live session remains active until stopped or an error is shown.
- Partial/final transcript behavior is visible and understandable.
- TTS can be interrupted by user speech.
- Microphone failure produces a recoverable error.
- No audio is persisted unless the user explicitly enables recording.
- CPU/RAM/latency metrics are recorded on minimum supported hardware.
