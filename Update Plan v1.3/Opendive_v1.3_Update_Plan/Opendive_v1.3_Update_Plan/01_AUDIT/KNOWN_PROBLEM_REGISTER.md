# Known Problem Register — Initial User-Reported Issues

These are reported symptoms, not yet verified root causes. The coding agent must reproduce and trace each issue.

| ID | Area | Reported symptom | Required investigation | Done when |
|---|---|---|---|---|
| P-01 | UI/UX | UI feels like generic AI-generated UI (“AI slop”) | Inspect hierarchy, spacing, typography, states, icons, responsiveness, consistency | A documented design system and reviewed screens exist |
| P-02 | Stability | Many errors and bugs | Run app, inspect logs, test flows, classify crashes and regressions | Critical/high bugs fixed or explicitly blocked with evidence |
| P-03 | Feature completeness | Missing basic features | Compare UI controls with actual backend capabilities | No dead controls; every visible feature has a working path |
| P-04 | Model selection | Model selector missing/incomplete/broken | Trace selected provider/model from UI through request construction | User selection is persisted and the actual request uses it |
| P-05 | Auto model selection | Automatic selection does not work | Trace capability discovery, fallback, errors, quota handling | Auto mode selects a valid available model and explains decisions |
| P-06 | Providers | Provider can be saved but replies do not work | Validate credentials, endpoint, model ID, headers, streaming and error parsing | Each supported provider passes a real connection and chat test |
| P-07 | Agent | Product behaves like a normal chatbot | Inspect planning, tool registry, execution loop, state and results | Agent can complete at least defined multi-step Windows tasks |
| P-08 | Voice | Voice does not work / appears to require Gemini | Inspect audio capture, permissions, STT/TTS and lifecycle | Offline voice input and local TTS work without cloud API |
| P-09 | Continuous voice | User wants one activation and ongoing live listening | Inspect microphone session, VAD, partial transcripts, interruption | Session remains active until user stops it or permission/device fails |
| P-10 | Computer use | Freefall/Skydive-like capabilities absent | Compare reference capabilities with current Windows tools | Supported Windows actions work under explicit permissions |
| P-11 | Installer | Current installation experience is insufficient | Inspect packaging, upgrade/uninstall, permissions and onboarding | Windows setup wizard and clean upgrade/uninstall tests pass |
| P-12 | System awareness | No reliable local environment map | Inspect existing inventory and storage | Consent-based inventory is created, refreshed and queryable |

## Audit evidence required

For every issue, record:
- Reproduction steps.
- Expected result.
- Actual result.
- Relevant source files/functions.
- Logs or stack traces.
- Root cause (only when supported by evidence).
- Fix proposal.
- Regression test.

Do not label an issue “fixed” because the screen looks correct. Verify the real execution path.
