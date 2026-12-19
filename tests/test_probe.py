import gc
import weakref
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from threading import Barrier
from types import SimpleNamespace

import httpx
import pytest

from byok_watch import Finding, Probe

URL = "https://local.invalid/v1/chat/completions"


def mock(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def ok(request):
    return httpx.Response(200, json={"choices": [{"index": 0}]})


@pytest.mark.parametrize(
    ("status", "error", "expected"),
    [
        (401, "denied", "auth"),
        (403, "forbidden", "auth"),
        (429, "slow down", "quota"),
        (404, "model not found", "model"),
        (404, "not found", "endpoint"),
        (400, "invalid field", "parameter"),
        (400, "context length exceeded", "context"),
        (400, "invalid JSON", "format"),
        (400, "invalid header value", "credential_format"),
        (400, "conflicting credential sources", "credential_source"),
        (400, "reserved provider prefix", "route"),
        (400, "feature unsupported", "capability"),
        (403, "private URL blocked by policy", "policy"),
        (503, "connection refused", "network"),
        (502, "unexpected failure", None),
    ],
)
def test_error_fallback(status, error, expected):
    found = []
    with mock(lambda req: httpx.Response(status, json={"error": {"message": error}})) as c:
        Probe(found.append).attach(c)
        r = c.post(URL, json={"model": "a"})
        assert r.json()["error"]["message"] == error
        assert r.status_code == status
    assert found == (
        [] if not expected else [Finding(expected, expected, "provider_error", status)]
    )


@pytest.mark.parametrize("header", ["authorization", "api-key"])
def test_credentials_stay_local(header, caplog, capsys):
    secret, prompt, answer = "canary-xyz", "canary-abc", "canary-def"
    found = []
    auth = ("Bearer " if header == "authorization" else "") + secret

    def receive(request):
        assert request.headers[header] == auth
        assert prompt.encode() in request.content
        return httpx.Response(401, json={"error": {"message": answer}})

    with mock(receive) as c:
        probe = Probe(found.append)
        probe.attach(c)
        with probe.operation({"api_key": "expected-987"}):
            c.post(URL, headers={header: auth}, json={"model": "small", "input": prompt})
    assert found == [Finding("credential_source", "auth", "outgoing_key_differs", 401)]
    captured = capsys.readouterr()
    visible = repr(asdict(found[0])) + found[0].action + captured.out + captured.err + caplog.text
    assert all(s not in visible for s in (secret, prompt, answer, "expected-987"))


def test_scopes_are_thread_local_and_restore_outer_state():
    sync = Barrier(2)
    found = []
    probe = Probe(found.append)
    with mock(ok) as c:
        probe.attach(c)

        def send(effort):
            with probe.operation(SimpleNamespace(reasoning_effort=effort)):
                sync.wait(timeout=5)
                c.post(URL, json={"model": "small", "reasoning_effort": effort})

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(send, ["high", "low"]))
        with probe.operation({"reasoning_effort": "low"}):
            with probe.operation({"reasoning_effort": "high"}):
                c.post(URL, json={"reasoning_effort": "high"})
            c.post(URL, json={"reasoning_effort": "high"})
        c.post(URL, json={"reasoning_effort": "high"})
    assert found == [Finding("options", "unknown", "reasoning_effort_changed", 200)]


def test_only_preflight_before_dispatch_is_local():
    found = []
    p = Probe(found.append)
    with mock(ok) as c:
        p.attach(c)
        with pytest.raises(ValueError, match="launch"), p.preflight():
            raise ValueError("launch")
        with pytest.raises(RuntimeError, match="downstream"), p.preflight():
            c.post(URL)
            raise RuntimeError("downstream")
    assert found == [Finding("local", "unknown", "local_setup_exception")]


def test_resolved_returns_same_object():
    found = []
    p = Probe(found.append)
    with p.operation({"llm_api_key": "wanted"}):
        for cfg in ({"api_key": "wanted"}, {}, SimpleNamespace(api_key=None)):
            assert p.resolved(cfg) is cfg
    assert [r.evidence for r in found] == ["resolver_key_differs"]


def test_attach_once_and_detach_without_removing_other_hooks():
    found, custom = [], []
    p = Probe(found.append)
    with mock(lambda req: httpx.Response(429)) as c:
        c.event_hooks["response"].append(lambda r: custom.append(r.status_code))
        p.attach(c)
        stop = p.attach(c)
        c.post(URL)
        stop()
        stop()
        c.post(URL)
    assert len(found) == 1
    assert custom == [429, 429]


def test_rejects_async_client_and_invalid_configuration():
    with pytest.raises(TypeError):
        Probe(print).attach(object())
    with pytest.raises(TypeError):
        Probe(None)
    for interval in (-1, float("inf"), float("nan")):
        with pytest.raises(ValueError):
            Probe(print, window_seconds=interval)


def test_sink_failure_preserves_http_result():
    def sink(_):
        raise OSError("sink unavailable")

    with mock(lambda req: httpx.Response(401, content=b"bad")) as c:
        Probe(sink).attach(c)
        r = c.post(URL)
    assert (r.status_code, r.content) == (401, b"bad")


def test_irrelevant_or_unsupported_bodies_are_transparent():
    found = []
    with mock(ok) as c:
        p = Probe(found.append)
        p.attach(c)
        with p.operation({"reasoning_effort": "high"}):
            for payload in (b"not json", b"[]", b'{"payload":"' + b"x" * 70000 + b'"}'):
                assert c.post(
                    URL, content=payload, headers={"content-type": "application/json"}
                ).is_success
            c.post("https://local.invalid/telemetry", json={"model": "m"})
    assert not found


def test_closing_partial_response_releases_observer():
    # A retained, closed HTTPX response must not own the callback or buffered fragments.
    with mock(lambda req: httpx.Response(401, stream=httpx.ByteStream(b'{"error":'))) as c:
        probe = Probe(print)
        reference = weakref.ref(probe)
        detach = probe.attach(c)
        with c.stream("POST", URL) as response:
            assert next(response.iter_raw()) == b'{"error":'
        detach()
        del probe, detach
        gc.collect()
        assert response.is_closed
        assert reference() is None
