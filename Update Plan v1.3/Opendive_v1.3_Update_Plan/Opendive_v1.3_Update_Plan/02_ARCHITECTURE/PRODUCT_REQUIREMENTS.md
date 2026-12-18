# Opendive v1.3 — Product Requirements

## Product definition

Opendive is a Windows-first AI desktop agent that can understand natural-language requests, perceive permitted desktop context, plan tasks, operate approved tools, and report verified outcomes.

It must not be presented as an autonomous agent if it only generates instructions or simulated tool results.

## Core engines

### 1. AI and Provider Engine
- Provider registry with explicit supported-provider definitions.
- Add/edit/remove provider configuration.
- Secure credential storage using Windows-protected storage where appropriate.
- Model discovery when the provider supports it.
- Manual model selection.
- Auto model selection based on task type, model capabilities, availability and user policy.
- Configurable fallback chain.
- Streaming responses where supported.
- Clear errors for invalid key, unsupported model, rate limit, network failure and malformed response.
- “Test connection” and “Test model” actions.
- Never silently switch to a different model without showing the user the selected fallback policy.

### 2. Agent Engine
- Task intake and clarification when necessary.
- Plan generation with visible steps.
- Tool registry with schemas and permission levels.
- Tool execution with timeout, cancellation and error handling.
- Results must come from actual tool output.
- Progress and activity timeline.
- Retry only when safe and bounded.
- Ask before destructive, external, financial, privacy-sensitive or irreversible actions.
- Keep chat-only mode distinct from computer-action mode.

### 3. Voice Engine
- Local/offline speech-to-text (STT).
- Local voice activity detection (VAD).
- Local text-to-speech (TTS).
- Continuous microphone session with clear listening indicator.
- Partial transcript display when supported by the chosen local STT runtime.
- Push-to-talk fallback.
- Barge-in: user speech can stop current TTS playback.
- Device selection, input level, language and model settings.
- No audio recording retained by default.
- Clear microphone on/off control and visible state.

### 4. Vision and Computer-Use Engine
- Explicit screen capture permission and visible active indicator.
- Screenshot-based visual context.
- Windows-native mouse/keyboard actions through a controlled adapter.
- Window/application discovery.
- Browser interaction through a supported automation layer.
- Tool-level allowlist and user confirmation for risky actions.
- Never claim an action succeeded until verified from application state or tool output.

### 5. System Intelligence Engine
- Consent-based hardware and OS inventory.
- Installed application inventory using appropriate Windows sources.
- Development runtime/tool detection.
- Drive capacity and free-space metadata.
- Environment variable names and selected tool paths only where needed; never collect secret values.
- Refresh on demand and periodic/detected changes.
- Local database with schema versioning and migrations.
- Exclusion lists and data deletion controls.

### 6. Memory and Context Engine
- Conversation context separated from system inventory.
- User-controlled persistent memory.
- Local data retention settings.
- Search/index only approved locations.
- Do not index secrets, browser profiles, credential stores or private keys.
- Allow inspect, clear and export controls.

### 7. UI and Desktop Shell
- Consistent design system.
- Strong visual hierarchy and readable typography.
- High-quality icons from a maintained icon library.
- Empty, loading, success, error, disabled and permission-denied states.
- Keyboard navigation and accessible focus states.
- Responsive layouts and sensible window resizing.
- No decorative controls that do nothing.

## Non-goals for v1.3

- Silent unrestricted access to the entire computer.
- Uploading a full disk index to a cloud service.
- Collecting passwords, cookies, tokens or private keys.
- Claiming perfect real-time transcription on all hardware.
- Guaranteeing every third-party provider works without provider-specific configuration.
