"""Small existing host, with one HTTPX client and a buffered streaming response."""

from types import SimpleNamespace

import httpx
from openai import OpenAI

from byok_watch import Probe


class Chat:
    def __init__(self, base_url, preferences, on_finding):
        self.base_url = base_url
        self.preferences = preferences
        self.http = httpx.Client(trust_env=False)
        self.probe = Probe(on_finding)
        self.probe.attach(self.http)

    def close(self):
        self.http.close()

    def _launch(self):
        if self.http.is_closed:
            raise RuntimeError("Client has shut down")

    def _resolve(self):
        return SimpleNamespace(api_key=self.preferences["api_key"])

    def send(self, prompt):
        with self.probe.preflight():
            self._launch()
        with self.probe.operation(self.preferences):
            cfg = self.probe.resolved(self._resolve())
            return self._generate(cfg, prompt)

    def _generate(self, cfg, prompt):
        client = OpenAI(
            http_client=self.http, base_url=self.base_url, api_key=cfg.api_key, max_retries=0
        )
        stream = client.chat.completions.create(
            model=self.preferences["model"],
            stream=True,
            messages=[{"role": "user", "content": prompt}],
            reasoning_effort=self.preferences["reasoning_effort"],
        )
        with stream:
            return "".join(c.choices[0].delta.content or "" for c in stream if c.choices)
