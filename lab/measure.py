"""Exercise the actual before/after examples, count edits, and measure local overhead."""

import difflib
import inspect
import json
import platform
from contextlib import nullcontext
from importlib import import_module
from statistics import median
from time import perf_counter_ns

import httpx
import openai

from byok_watch import Probe

from .provider import MODEL, provider
from .run import OUT, verify


def edits(srv):
    modules = ["before", "client_hooks", "scope", "settings", "deep"]
    stats = {}
    for module in modules:
        impl = import_module("lab.fixtures." + module)
        code = inspect.getsource(impl).splitlines(keepends=True)
        events = []
        prefs = dict(api_key=srv.key, model=MODEL, reasoning_effort="medium")
        if module == "before":
            base = code
            host = impl.Chat(srv.base + "/v1", prefs)
        else:
            diff = list(difflib.unified_diff(base, code, "before.py", module + ".py"))
            (OUT / (module + ".diff")).write_text("".join(diff))
            added, deleted = [sum(line.startswith(c) for line in diff[2:]) for c in "+-"]
            stats[module] = dict(added=added, deleted=deleted, net=added - deleted)
            host = impl.Chat(srv.base + "/v1", prefs, events.append)
        try:
            assert host.send(srv.prompt) == srv.reply_text
            assert not events
        finally:
            host.close()
        try:
            host.send(srv.prompt)
        except RuntimeError:
            pass
        else:
            raise AssertionError("host did not propagate launch error")
        assert [e.code for e in events] == (["local"] if module == "deep" else [])
    from .fixtures import default_before, default_settings

    events = []
    prefs = dict(api_key=srv.key, model=MODEL, reasoning_effort="medium")
    for fn in (default_before.send, default_settings.send):
        extra = [events.append] if fn is default_settings.send else []
        result = fn(srv.base + "/v1", prefs, srv.prompt, *extra)
        assert result.choices[0].message.content == srv.reply_text and not events
    diff = list(
        difflib.unified_diff(
            inspect.getsource(default_before).splitlines(keepends=True),
            inspect.getsource(default_settings).splitlines(keepends=True),
            "default_before.py",
            "default_settings.py",
        )
    )
    (OUT / "default_settings.diff").write_text("".join(diff))
    a, d = [sum(line.startswith(c) for line in diff[2:]) for c in "+-"]
    stats["default_settings"] = dict(added=a, deleted=d, net=a - d)
    return stats


def timing(srv):
    # Interleaved groups. The host and observer see the same successful call.
    samples = {tier: [] for tier in ("off", "http", "settings")}
    events = []
    probe = Probe(events.append)
    prefs = dict(api_key=srv.key, reasoning_effort="medium")
    body = {
        "model": MODEL,
        "messages": [{"role": "user", "content": srv.prompt}],
        "reasoning_effort": prefs["reasoning_effort"],
    }
    with httpx.Client(trust_env=False, headers={"Authorization": "Bearer " + srv.key}) as client:
        endpoint = srv.base + "/v1/chat/completions"
        for block in range(13):
            levels = list(samples)
            for tier in levels[block % 3 :] + levels[: block % 3]:
                stop = probe.attach(client) if tier != "off" else None
                for _ in range(20):
                    tic = perf_counter_ns()
                    with probe.operation(prefs) if tier == "settings" else nullcontext():
                        r = client.post(endpoint, json=body)
                        payload = r.json()
                    us = (perf_counter_ns() - tic) / 1000
                    assert payload["choices"][0]["message"]["content"] == srv.reply_text
                    if block:
                        samples[tier].append(us)
                if stop:
                    stop()
    assert not events
    return {
        k: {
            "requests": len(v),
            "median_us": round(median(v), 1),
            "p95_us": round(sorted(v)[int(0.95 * len(v)) - 1], 1),
        }
        for k, v in samples.items()
    }


if __name__ == "__main__":
    verify()
    OUT.mkdir(exist_ok=True, parents=True)
    with provider() as s:
        data = {
            "python": platform.python_version(),
            "httpx": httpx.__version__,
            "openai": openai.__version__,
            "host_edits": edits(s),
            "loopback": timing(s),
        }
    (OUT / "measurement.json").write_text(json.dumps(data, indent=2) + "\n")
    print(data)
