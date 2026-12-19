"""Pairing only makes sense if both operations belong to the same request context."""

import json

import httpx
import pytest

from byok_watch import Probe

BASE = "https://one.invalid"
URL = BASE + "/v1/chat/completions"
PLAIN = {"model": "small", "messages": [{"role": "user", "content": "hello"}]}
TOOLS = {**PLAIN, "tools": [{"type": "function", "function": {"name": "read"}}]}


def serve(request):
    if request.method == "GET":
        items = [{"id": "example"}] if "/v1/" in request.url.path else []
        return httpx.Response(200, json={"data": items})
    if "tools" in json.loads(request.content):
        return httpx.Response(400, json={"error": {"message": "rejected"}})
    return httpx.Response(200, json={"choices": [1]})


@pytest.mark.parametrize(
    ("url", "payload", "headers", "expected"),
    [
        (URL, TOOLS, {}, ["capability"]),
        (URL, dict(reversed(list(TOOLS.items()))), {}, ["capability"]),
        (URL, dict(TOOLS, model="other"), {}, []),
        (URL, dict(TOOLS, messages=[]), {}, []),
        (URL, TOOLS, {"Authorization": "Bearer other"}, []),
        (URL, TOOLS, {"OpenAI-Organization": "other"}, []),
        (URL, TOOLS, {"OpenAI-Project": "other"}, []),
        (URL + "?version=other", TOOLS, {}, []),
        (URL.replace("one", "two"), TOOLS, {}, []),
        (BASE + "/responses", TOOLS, {}, []),
    ],
)
def test_only_matching_tool_calls(url, payload, headers, expected):
    events = []
    with httpx.Client(transport=httpx.MockTransport(serve)) as c:
        Probe(events.append).attach(c)
        c.post(URL, json=PLAIN)
        c.post(url, json=payload, headers=headers)
    assert [e.code for e in events] == expected


def test_discovery_requires_real_comparison():
    events = []
    with httpx.Client(transport=httpx.MockTransport(serve)) as c:
        Probe(events.append).attach(c)
        c.get(BASE + "/v1/models")
        c.get(BASE + "/models")
        c.get(BASE + "/v1/models", headers={"api-key": "different"})
        assert not events
        c.get(BASE + "/v1/models")
    assert [e.code for e in events] == ["protocol"]


def test_comparison_expiry(monkeypatch):
    from byok_watch import watch

    clock = [2.0]
    monkeypatch.setattr(watch, "time", type("Clock", (), {"monotonic": lambda: clock[0]}))
    events = []
    with httpx.Client(transport=httpx.MockTransport(serve)) as c:
        Probe(events.append, window_seconds=1).attach(c)
        c.post(URL, json=PLAIN)
        clock[0] += 2
        c.post(URL, json=TOOLS)
        assert events == []
        c.post(URL, json=PLAIN)
        c.post(URL, json=TOOLS)
        assert events[0].code == "capability"
