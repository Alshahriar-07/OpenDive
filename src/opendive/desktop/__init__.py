"""Opendive Desktop: the native Windows application.

The package wraps the existing brain (providers, safety gate, planner, Live
voice) in a desktop process that:

- starts the brain as a hidden child process and owns its lifetime,
- is the protocol client (screen frames, mouse/keyboard input, voice),
- stores credentials with Windows DPAPI,
- shows the main UI in a native WebView2 window,
- draws the Skydive-style floating overlay (cursor companion, captions,
  annotations) on a transparent click-through layer.
"""
