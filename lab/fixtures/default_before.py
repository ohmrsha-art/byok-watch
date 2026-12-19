"""Host using the OpenAI SDK without an existing HTTPX client."""

from openai import OpenAI


def send(base_url, prefs, prompt):
    with OpenAI(base_url=base_url, api_key=prefs["api_key"]) as client:
        return client.chat.completions.create(
            model=prefs["model"],
            messages=[{"role": "user", "content": prompt}],
            reasoning_effort=prefs["reasoning_effort"],
        )
