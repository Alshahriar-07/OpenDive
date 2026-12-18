# M3 — Installer and legal deliverables

Use a custom branded Windows bootstrapper/wizard with an Opera GX-level sense of polish, not copied branding/assets. Evaluate the existing Windows stack; if it cannot support robust install/rollback, evaluate WiX Burn or Inno Setup for packaging with a custom front end.

Screens: Welcome, compatibility, Terms & Privacy, install location, components, real progress, complete. Provide retry/cancel/rollback and upgrade/uninstall. Never fake progress.

Unsigned installers can trigger SmartScreen. Prefer Authenticode signing and timestamping. If unsigned, disclose that clearly and publish SHA-256 hashes. Never tell users to bypass warnings.

## Mandatory first-use cloud disclosure
Before the first cloud screen/voice request, show a clear disclosure:
- what is sent (screen frames, selected text/context, audio/transcript, prompt)
- which provider receives it
- why it is sent
- whether it may be retained under that provider's policy
- how to switch to local mode or disable cloud processing
Require explicit consent. A provider/model change must update the disclosure context. Private Mode must state which selected window is captured.
