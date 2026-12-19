"""Host using the OpenAI SDK without an existing HTTPX client."""

from openai import DefaultHttpxClient, OpenAI

from byok_watch import Probe


def send(base_url, prefs, prompt, on_finding):
    probe = Probe(on_finding)
    http = DefaultHttpxClient()
    probe.attach(http)
    with (
        OpenAI(base_url=base_url, api_key=prefs["api_key"], http_client=http) as client,
        probe.operation(prefs),
    ):
        return client.chat.completions.create(
            model=prefs["model"],
            messages=[{"role": "user", "content": prompt}],
            reasoning_effort=prefs["reasoning_effort"],
        )
