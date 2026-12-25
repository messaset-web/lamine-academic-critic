# Optional free model fallbacks

The literary research engine keeps Gemini as its primary analysis provider. If Gemini
returns an authentication, quota, rate-limit, or temporary service error, it may try
independently configured providers in this order:

1. Groq, when `GROQ_API_KEY` is configured.
2. OpenRouter, when `OPENROUTER_API_KEY` is configured.

No key is generated, rotated, or copied automatically. Each provider has its own
account-level limits; adding multiple keys to the same provider account does not
multiply those limits.

## Render environment variables

Add only the providers you have independently registered for:

- `GROQ_API_KEY`: optional Groq API key.
- `GROQ_MODEL`: optional model ID; defaults to `openai/gpt-oss-120b`.
- `OPENROUTER_API_KEY`: optional OpenRouter API key.
- `OPENROUTER_MODEL`: optional model ID; defaults to `openrouter/free`.

**Free-use guard:** OpenRouter requests are rejected locally unless the model is
`openrouter/free` or its model ID ends in `:free`. Do not add paid model IDs.
Do not enable provider billing or add credits. OpenRouter's free-model limits are
account-level and can change; failed requests may also count toward limits.

Groq limits are also organization-level and vary by model. Check the provider's
current limits before enabling it. A fallback is an availability path, not a promise
of unlimited service or identical model quality.

The existing Gemini key remains the primary credential. Never place key values in
source control, issue comments, logs, or client-side code.
