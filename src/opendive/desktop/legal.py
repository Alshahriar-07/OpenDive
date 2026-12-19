"""Privacy Policy and Terms of Service text for Opendive v2.1.

The installer wizard shows this text before install, and the app shows it later
in Settings > Legal. The text describes what the app really does.
"""

PRIVACY_POLICY = """Opendive Privacy Policy

Last updated: 19 December 2026

Opendive is a hands-free desktop assistant that runs on your Windows PC. This policy describes the data Opendive handles and where it goes.

1. Microphone and wake word
- Opendive uses your microphone when Live Voice Mode is on, when you hold the mic button, or when the wake word listener is enabled.
- The wake word ("Opendive", "Open Drive" or "Open Dive") is detected on this PC by an offline speech model. Wake-word audio is not sent to any server.
- While Live Voice Mode is on, your voice is sent to the AI provider you selected (Google Gemini by default) so it can answer you.
- You can turn the wake word off at any time in Settings.

2. Data sent to your AI provider
- Opendive sends your spoken words, typed requests, screen captures (when a task runs), and the conversation context to the AI provider you selected. The default provider is Google Gemini. Other providers (for example OpenAI or Anthropic) receive data only if you choose them.
- The provider processes that data under its own terms and privacy policy.
- If you choose a local provider (for example Ollama or LM Studio on this PC), the data stays on this PC.
- Opendive has no analytics, telemetry or usage tracking of its own.

3. Data stored on this PC
- Settings, conversation transcripts, workflows, logs, the local action log and audit records are stored in %APPDATA%\\Opendive and %LOCALAPPDATA%\\Opendive. The action log records each action and confirmation on this PC only and is never uploaded.
- API keys are encrypted with Windows Data Protection (DPAPI) for your Windows user account and stored in %APPDATA%\\Opendive\\secrets.dat. Keys are never shown again by the app, never written to settings files and never included in logs or release files.

4. Permissions and your control
- There are exactly two safety modes, chosen in Settings > Safety.
- Normal (the default): everything runs without asking, except a few irreversible or high-risk actions: bulk deleting files, formatting or wiping drives, uninstalling system software, sending money, and changing system security settings. Those require approval through a small inline confirmation on the Island ("...? Say or tap Yes"). If you do not answer within 8 seconds it counts as No.
- Max: Opendive acts on this PC without asking and without restrictions. Selecting Max shows one message the first time; your choice is remembered, and a small blue MAX tag shows on the Island while it is on.
- In both modes, pressing Esc twice quickly stops everything immediately (actions, voice and running tasks) from any app.
- Opendive never bypasses Windows User Account Control (UAC) and never sends input to apps that Windows blocks.

5. Workflows
- Scheduled workflows run only while Opendive is running and send their task to your selected provider when they run.

6. Deleting your data
- You can clear history and settings in the app or delete %APPDATA%\\Opendive and %LOCALAPPDATA%\\Opendive yourself. Uninstalling keeps these folders unless you remove them.

7. Contact
- Source code and issue tracker: https://github.com/Alshahriar-07/Opendive
"""

TERMS_OF_SERVICE = """Opendive Terms of Service

Last updated: 19 December 2026

By installing or using Opendive you agree to these terms.

1. License
- Opendive is free software released under the GNU General Public License version 3 (GPL-3.0-only). You may use, study, share and modify it under that license.

2. Your AI provider account
- Opendive does not include an AI subscription or API key. You must provide your own API key for the AI provider you choose (Google Gemini by default), or use a local model.
- Your use of a provider is governed by that provider's terms, and any fees are between you and the provider.

3. Your responsibilities
- Use Opendive only on computers and accounts you are allowed to use.
- Review what the assistant plans to do. You are responsible for actions you allow it to run, including actions it takes without asking: in Normal mode everything outside the short high-risk list runs without a prompt, and in Max mode nothing asks. Max mode is used at your own risk; pressing Esc twice stops everything at any time.
- Do not use Opendive to break the law, to access systems without permission, or to bypass security controls such as UAC.

4. No warranty
- Opendive is provided "as is", without warranty of any kind. AI models can make mistakes. Actions such as deleting files, installing software or changing settings are at your own risk.

5. Limitation of liability
- To the extent allowed by law, the authors are not liable for any loss or damage caused by the use of Opendive.

6. Changes
- These terms may change in future versions. A new version ships with updated terms that you can read in Settings > Legal.

7. Contact
- Source code and issue tracker: https://github.com/Alshahriar-07/Opendive
"""

LEGAL = {"privacy": PRIVACY_POLICY, "terms": TERMS_OF_SERVICE}
