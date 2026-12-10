"""Minimal LLM client: Mistral (default) or Anthropic Claude, over plain HTTP.

We call the REST APIs directly with `requests` instead of vendor SDKs, so the
whole request is visible here: URL, headers and JSON body.
"""

import os
import time

import requests

MISTRAL_URL = "https://api.mistral.ai/v1/chat/completions"
ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"


class LLMError(Exception):
    """Raised when the LLM call fails after retries or is misconfigured."""


def provider_name():
    return os.getenv("LLM_PROVIDER", "mistral").strip().lower()


def model_name():
    if provider_name() == "anthropic":
        return os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5")
    return os.getenv("MISTRAL_MODEL", "mistral-small-latest")


def _post_with_retries(url, headers, body, attempts=3):
    """POST JSON; retry on rate limits (429) and server errors (5xx)."""
    for attempt in range(1, attempts + 1):
        try:
            response = requests.post(url, headers=headers, json=body, timeout=90)
        except requests.RequestException as error:
            if attempt == attempts:
                raise LLMError(f"Could not reach the LLM API ({error}).") from error
            time.sleep(2 * attempt)
            continue

        if response.status_code == 200:
            return response.json()
        if response.status_code in (401, 403):
            raise LLMError("The LLM API rejected the API key. Check your .env file.")
        if response.status_code == 402:
            raise LLMError("The LLM account has no active plan or credit. "
                           "On Mistral, activate a plan (the free 'Experiment' tier works).")
        if response.status_code == 429 or response.status_code >= 500:
            if attempt < attempts:
                time.sleep(2 * attempt)  # wait 2s, then 4s
                continue
        raise LLMError(f"LLM API error {response.status_code}: {response.text[:300]}")


def ask(system_prompt, user_prompt):
    """Send one prompt and return the model's reply as text."""
    if provider_name() == "anthropic":
        key = os.getenv("ANTHROPIC_API_KEY", "").strip()
        if not key:
            raise LLMError("ANTHROPIC_API_KEY is not set. Copy .env.example to .env.")
        data = _post_with_retries(
            ANTHROPIC_URL,
            headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
            body={
                "model": model_name(),
                "max_tokens": 800,
                "temperature": 0,
                "system": system_prompt,
                "messages": [{"role": "user", "content": user_prompt}],
            },
        )
        return data["content"][0]["text"]

    key = os.getenv("MISTRAL_API_KEY", "").strip()
    if not key:
        raise LLMError("MISTRAL_API_KEY is not set. Copy .env.example to .env.")
    data = _post_with_retries(
        MISTRAL_URL,
        headers={"Authorization": f"Bearer {key}"},
        body={
            "model": model_name(),
            "temperature": 0,  # same input, (nearly) same output
            "response_format": {"type": "json_object"},  # force valid JSON
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        },
    )
    return data["choices"][0]["message"]["content"]
