"""NVIDIA hosted LLM via the OpenAI-compatible endpoint. Any failure returns None and
callers fall back to plain templates, so the product never breaks because of the LLM.
Only send summarized facts (no raw readings). Hosted API runs outside India; for DISCOM
work you will need in-India hosting."""
import logging

log = logging.getLogger(__name__)


def complete(system, user, settings, max_tokens=900):
    if not settings.nvidia_api_key:
        return None
    try:
        from openai import OpenAI
        client = OpenAI(base_url=settings.nvidia_base_url, api_key=settings.nvidia_api_key, timeout=60)
        r = client.chat.completions.create(
            model=settings.nvidia_model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            temperature=0.2,
            max_tokens=max_tokens,
        )
        return r.choices[0].message.content
    except Exception as e:  # network, 401/403, model not enabled, etc.
        log.warning("NVIDIA LLM call failed: %s", e)
        return None
