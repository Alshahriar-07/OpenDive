# M2 — Screen streaming, privacy and token budgets

## Capture pipeline
Implement a bounded pipeline:
`Windows capture → downscale → change detection → privacy filter → frame scheduler → selected vision/model request`.
- Capture at a low configurable base rate (target 2 FPS while observing; never assume full-rate video is needed).
- Send frames only when meaningful visual change is detected, on explicit request, or when a tool action needs verification.
- Downscale before transmission (initial target max 1280 px on the longest edge; make configurable).
- Use perceptual hash/region diff to suppress near-identical frames. Add a periodic keyframe only when required to recover context.
- Avoid continuous full-resolution uploads.
- Maintain a per-task frame budget and per-request vision token budget. Initial defaults: max 12 transmitted frames per task and max 8,000 vision input tokens per task; expose settings and measure actual provider usage. If provider reports token usage, use actual usage. These are safety ceilings, not a promise that all models tokenize images identically.
- Show frame count, estimated/actual token use, and remaining budget. Pause capture when budget is reached and ask before continuing.
- Never send frames to a cloud provider without the first-use disclosure and the relevant user action/consent.

## Private mode
Private mode captures only the selected application/window, not the full desktop.
- User explicitly selects the target window.
- Show a persistent Private Mode indicator and target app name.
- Exclude other windows, notifications, desktop and unrelated displays.
- If target-window capture is unsupported, fail closed; do not silently fall back to full-screen capture.

## Timing and smoothness
Measure capture, downscale, change detection, queue wait, upload, model response and render latency. Do not invent FPS or smoothness claims. Avoid blocking the UI thread; use bounded queues and drop stale frames rather than building latency.
