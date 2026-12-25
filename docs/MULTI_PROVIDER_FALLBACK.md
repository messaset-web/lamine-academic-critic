# Optional free model fallbacks

The literary research engine keeps Gemini as its primary analysis provider. If Gemini
returns an authentication, quota, rate-limit, or temporary service error, it may try
independently configured providers in this order:

1. Groq, when `GROQ_API_KEY` is configured.
2. OpenRouter, when `OPENROUTER_API_KEY` is configured.
3. Cloudflare Workers AI, when both its account ID and API token are configured.

No key is generated, rotated, or copied automatically. Each provider has its own
account-level limits; adding multiple keys to the same provider account does not
multiply those limits.

## Render environment variables

Add only the providers you have independently registered for:

- `GROQ_API_KEY`: optional Groq API key.
- `GROQ_MODEL`: optional model ID; defaults to `openai/gpt-oss-120b`.
- `OPENROUTER_API_KEY`: optional OpenRouter API key.
- `OPENROUTER_MODEL`: optional model ID; defaults to `openrouter/free`.
- `CLOUDFLARE_ACCOUNT_ID`: optional Cloudflare account ID.
- `CLOUDFLARE_API_TOKEN`: optional Workers AI API token with Workers AI Read and Edit permissions.
- `CLOUDFLARE_MODEL`: optional model ID; defaults to `@cf/zai-org/glm-4.7-flash`.

**Free-use guard:** OpenRouter requests are rejected locally unless the model is
`openrouter/free` or its model ID ends in `:free`. Do not add paid model IDs.
Do not enable provider billing or add credits. OpenRouter's free-model limits are
account-level and can change; failed requests may also count toward limits.

Groq limits are also organization-level and vary by model. Check the provider's
current limits before enabling it.

Cloudflare Workers AI uses its OpenAI-compatible Chat Completions endpoint. The
application locally allows only `@cf/zai-org/glm-4.7-flash` and
`@cf/google/gemma-4-26b-a4b-it`, which are listed as available on Workers Free.
The free allocation is 10,000 Neurons per account per day and resets at 00:00 UTC;
requests fail after the daily allocation is exhausted. Do not activate Workers Paid,
prepaid AI Gateway credits, or any paid billing method. Cloudflare is the final
fallback and is skipped unless both environment variables are present.

A fallback is an availability path, not a promise of unlimited service or identical
model quality. Gemini remains primary and source retrieval remains independent.

The existing Gemini key remains the primary credential. Never place key values in
source control, issue comments, logs, or client-side code.
