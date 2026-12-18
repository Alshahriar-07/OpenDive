# Provider and Model Selection — Required Behavior

## Configuration states

Each provider must have explicit states:
- Not configured
- Configured but untested
- Connected
- Authentication failed
- Provider unavailable
- Rate limited
- Misconfigured
- Disabled by user

## Model selection

Manual mode:
- User selects provider and model.
- Persist selection.
- Validate model/provider compatibility.
- Ensure the outgoing request uses the exact selected model ID.
- Show a useful error if the model is unavailable; do not silently replace it.

Auto mode:
- Determine task needs (text, vision, tool calling, context size, speed/cost preference).
- Filter to configured and available models with required capabilities.
- Rank candidates according to user settings.
- Select one and show the reason.
- Use only user-approved fallback rules.
- Log selection and fallback decisions without logging secrets or private prompt content.

## Provider test matrix

For every supported provider:
1. Validate base URL and authentication.
2. Fetch model list if supported.
3. Send a minimal non-destructive test request.
4. Verify response body and streaming.
5. Verify tool calling only if provider/model claims support it.
6. Test timeout, rate limit and invalid credential handling.
7. Confirm UI status reflects actual result.

## Critical rule

Saving a provider configuration is not proof that it works. The UI must show “Saved — not tested” until a real test succeeds.
