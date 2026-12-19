"""Host applications. These do not import the diagnosis rules or answer key."""

import json
from contextlib import nullcontext
from dataclasses import asdict
from types import SimpleNamespace

import httpx
from openai import APIStatusError, OpenAI

from byok_watch import Probe

from . import upstream
from .provider import MODEL

LEVELS = ["off", "http", "scope", "settings", "deep"]


class Host:
    def __init__(self, srv, level):
        self.s = srv
        self.level = LEVELS.index(level)
        self.events = []
        self.http = httpx.Client(trust_env=False, timeout=4)
        self.probe = Probe(self.events.append)
        if self.level:
            self.probe.attach(self.http)

    def client(self, key=None, suffix="/v1"):
        return OpenAI(
            base_url=self.s.base + suffix,
            api_key=key or self.s.key,
            http_client=self.http,
            max_retries=0,
        )

    def scope(self, preferences=None):
        if self.level < 2:
            return nullcontext()
        return self.probe.operation(preferences if self.level >= 3 else None)

    def preflight(self):
        return self.probe.preflight() if self.level >= 4 else nullcontext()

    def chat(self, client, text=None, **kwargs):
        return client.chat.completions.create(
            model=MODEL, messages=[{"role": "user", "content": text or self.s.prompt}], **kwargs
        )


def lost_option(h, fixed):
    client = h.client()
    off = {"thinking": {"type": "disabled"}}
    with h.scope(off):
        assert h.chat(client, extra_body=off).usage.completion_tokens_details.reasoning_tokens == 0
    advanced = {"thinking": {"type": "enabled"}}
    if fixed:
        advanced["thinking"]["budget_tokens"] = 1024
    unsupported = set()
    try:
        with h.scope(advanced):
            h.chat(client, extra_body=advanced)
    except APIStatusError as exc:
        assert exc.status_code == 400
        unsupported.add("thinking")
    with h.scope(off):
        sent = {k: v for k, v in off.items() if k not in unsupported}
        value = h.chat(client, extra_body=sent).usage.completion_tokens_details.reasoning_tokens
    return "reasoning" if value else "disabled"


def agent(h, fixed):
    settings = {"api_key": h.s.key}
    with h.scope(settings):
        client = h.client(settings["api_key"])
        assert client.models.list().data
        h.chat(client)
    runtime = {} if fixed else {"PROVIDER_KEY": h.s.bad}
    with h.scope(settings):
        h.chat(h.client(runtime.get("PROVIDER_KEY", settings["api_key"])))
    return "answered"


def stream(h, fixed):
    video = upstream.video(fixed)()
    video.client, video.model = h.client(), MODEL
    with h.scope():
        chunks = []
        try:
            for part in video.chat_stream(h.s.prompt, "How did it end?"):
                chunks.append(part)
        except IndexError:
            assert chunks == [h.s.reply_text]
            raise
    assert chunks == [h.s.reply_text]
    return "complete"


def discovery(h, fixed):
    with h.scope():
        try:
            first = h.client(suffix="/v1" if fixed else "").models.list().data
        except APIStatusError as exc:
            assert exc.status_code == 404
            first = []
        if not first:
            assert h.client().models.list().data
    return "listed" if first else "needed_version"


class LeaseExpired(RuntimeError):
    pass


def launch(h, fixed):
    with h.scope():
        try:
            with h.preflight():
                lease = {"expires": 2 if fixed else 0}
                if lease["expires"] < 1:
                    raise LeaseExpired("Local worker no longer owns launch")
        except LeaseExpired:
            return "launch_502"
        h.chat(h.client())
    return "started"


def tooling(h, fixed, *, same_prompt=False):
    client = h.client()
    with h.scope():
        h.chat(client)
    definitions = [
        {
            "type": "function",
            "function": {"name": "read_file", "parameters": {"type": "object", "properties": {}}},
        }
    ]
    with h.scope():
        h.chat(
            client,
            h.s.prompt if same_prompt else "Read the project file",
            tools=definitions,
            parallel_tool_calls=not fixed,
        )
    return "answered"


def effort(h, fixed):
    ui = SimpleNamespace(reasoning_effort="medium")
    defaults = SimpleNamespace(reasoning_effort="xhigh")
    with h.scope(ui):
        payload = {"effort": (ui if fixed else defaults).reasoning_effort}
        result = h.client().responses.create(model=MODEL, input=h.s.prompt, reasoning=payload)
    return result.reasoning.effort


def precedence(h, fixed):
    env = upstream.graph(fixed, {"SELFGRAPH_LLM_API_KEY_ENV": "UNSET_IN_LAB"})
    args = dict(llm_api_key=h.s.key, llm_provider="openai", llm_model=MODEL)
    if h.level >= 4:
        # A return-value hook at the internal provider builder, before validation.
        build = env["_build_llm"]
        env["_build_llm"] = lambda cfg: h.probe.resolved(build(cfg))
    with h.scope(args):
        config = env["_keyed_llm"](env["settings_from_env"](**args))
        assert config.api_key == h.s.key
    return "configured"


def rotation(h, fixed):
    prefs = {"api_key": h.s.key}
    pooled = h.client(prefs["api_key"])
    with h.scope(prefs):
        h.chat(pooled)
    prefs["api_key"] = h.s.bad
    if fixed:
        # Healthy control rotates to another accepted value and refreshes the session.
        prefs["api_key"] = h.s.alt
        pooled = h.client(prefs["api_key"])
    with h.scope(prefs):
        h.chat(pooled)
    try:
        with h.scope(prefs):
            h.chat(h.client(prefs["api_key"]))
    except APIStatusError as exc:
        assert exc.status_code == 401
        return "old_ok_new_rejected"
    return "both_ok"


CASES = [lost_option, agent, stream, discovery, launch, tooling, effort, precedence, rotation]
FAULTS = [
    "reasoning",
    "http_401",
    "IndexError",
    "needed_version",
    "launch_502",
    "http_400",
    "xhigh",
    "llm_auth_failed",
    "old_ok_new_rejected",
]
FIXES = [
    "disabled",
    "answered",
    "complete",
    "listed",
    "started",
    "answered",
    "medium",
    "configured",
    "both_ok",
]


def execute(srv, fn, fixed, level):
    h = Host(srv, level)
    start = len(srv.statuses)
    try:
        try:
            outcome = fn(h, fixed)
        except APIStatusError as exc:
            outcome = "http_" + str(exc.status_code)
        except upstream.ConfigError as exc:
            outcome = exc.code
        except IndexError:
            outcome = "IndexError"
    finally:
        h.http.close()
    events = [asdict(e) for e in h.events]
    assert not any(
        s in json.dumps(events) for s in (srv.key, srv.bad, srv.alt, srv.prompt, srv.reply_text)
    )
    # A later independent auth failure can follow an earlier key mismatch.
    # Preserve every event, with no ranking based on the target label.
    return {"outcome": outcome, "events": events, "statuses": srv.statuses[start:]}
