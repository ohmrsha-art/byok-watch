"""Stress the acquisition assumptions separately, without changing the nine-case score."""

import json
import secrets

import httpx

from byok_watch import Probe

from .provider import MODEL, provider
from .run import EXPECTED, OUT, verify
from .workloads import Host, discovery, execute, tooling


def paired(h, fixed):
    return tooling(h, fixed, same_prompt=True)


def one_check(srv, name, expected, scenario):
    h = Host(srv, "deep")
    before = len(srv.statuses)
    try:
        scenario(h)
        events = [event.code for event in h.events]
        assert events == expected, (name, events)
        return {"control": name, "events": events, "requests": len(srv.statuses) - before}
    finally:
        h.http.close()


def check():
    verify()
    out = []
    with provider() as srv:

        def record(name, expected, fn):
            out.append(one_check(srv, name, expected, fn))

        def no_retry(h):
            assert h.client(suffix="").models.list().data == []

        record("empty_list_no_alternate_attempt", [], no_retry)

        def different_key(h):
            h.chat(h.client())
            try:
                h.chat(
                    h.client(h.s.alt),
                    tools=[{"type": "function", "function": {"name": "test"}}],
                    parallel_tool_calls=True,
                )
            except Exception as e:
                assert getattr(e, "status_code", None) == 400

        record("different_credential_same_prompt", [], different_key)

        def on_purpose(h):
            with h.scope({"api_key": h.s.key}):
                h.chat(h.client(h.s.alt))

        record("intentional_key_delegation", ["credential_source"], on_purpose)

        def override(h):
            with h.scope({"reasoning_effort": "high"}):
                h.client().responses.create(
                    model=MODEL, input=h.s.prompt, reasoning={"effort": "low"}
                )

        record("deliberate_cost_cap", ["options"], override)

        def initial(h):
            with h.scope({"api_key": h.s.bad}):
                try:
                    h.chat(h.client(h.s.bad))
                except Exception as exc:
                    assert exc.status_code == 401

        record("invalid_first_key", ["auth"], initial)

        def local_error(h):
            try:
                with h.scope():
                    raise RuntimeError("No instrumented traffic")
            except RuntimeError:
                pass

        record("no_requests_without_local_hook", [], local_error)

        def nested(h):
            with h.scope({"api_key": h.s.key}):
                with h.scope({"api_key": h.s.alt}):
                    h.chat(h.client(h.s.alt))
                h.chat(h.client())

        record("nested_credential_scopes", [], nested)

        def invisible(h):
            with h.scope({"api_key": h.s.key}):
                with httpx.Client(trust_env=False) as other:
                    r = other.post(
                        h.s.base + "/v1/chat/completions",
                        json={"model": MODEL},
                        headers={"Authorization": "Bearer " + h.s.bad},
                    )
                    assert r.status_code == 401

        record("separate_uninstrumented_agent", [], invisible)

        def wrong_once(h):
            with h.scope({"api_key": h.s.bad}):
                h.chat(h.client())

        record("only_old_session_observed", ["credential_source"], wrong_once)

        def ignore(h):
            def broken_sink(_):
                raise RuntimeError("Sink unavailable")

            h.probe._emit = broken_sink
            wrong_once(h)

        record("sink_exception_does_not_break_chat", [], ignore)

        def detach(h):
            stop = h.probe.attach(h.http)
            wrong_once(h)
            stop()
            wrong_once(h)

        record("duplicate_install_and_detach", ["credential_source"], detach)

        for level in ("http", "deep"):
            data = execute(srv, paired, False, level)
            assert [e["code"] for e in data["events"]] == ["capability"]
            out.append(
                dict(control="same_prompt_tool_pair_" + level, events=["capability"], requests=2)
            )
        srv.unversioned_404 = True
        result = execute(srv, discovery, False, "http")
        assert [e["code"] for e in result["events"]] == ["endpoint", "protocol"]
        out.append(
            dict(
                control="discovery_404_already_in_baseline",
                events=["endpoint", "protocol"],
                requests=2,
            )
        )

    # A stream delivered in tiny chunks must stay lazy, unmodified and closable.
    seen, events = [], []
    secret = secrets.token_hex(20)
    body = (
        'data: {"choices":[{"delta":{"content":"' + secret + '"}}]}\n\n'
        'data: {"choices":[],"usage":{}}\n\ndata: [DONE]\n\n'
    ).encode()

    class Split(httpx.SyncByteStream):
        def __iter__(self):
            for byte in body:
                seen.append("next")
                yield bytes([byte])

        def close(self):
            seen.append("close")

    def exchange(request):
        return httpx.Response(200, stream=Split(), headers={"content-type": "text/event-stream"})

    probe = Probe(events.append)
    with httpx.Client(transport=httpx.MockTransport(exchange)) as c:
        probe.attach(c)
        try:
            with (
                probe.operation(),
                c.stream(
                    "POST",
                    "https://test.invalid/v1/chat/completions",
                    json={"stream": True, "model": MODEL},
                ) as r,
            ):
                assert not seen
                assert b"".join(r.iter_raw()) == body
                raise IndexError()
        except IndexError:
            pass
        assert seen == ["next"] * len(body) + ["close"]
        assert [e.code for e in events] == ["stream"] and secret not in repr(events)
    out.append(dict(control="one_byte_stream_unchanged", events=["stream"], requests=0))
    OUT.mkdir(exist_ok=True, parents=True)
    (OUT / "controls.json").write_text(json.dumps(out, indent=2) + "\n")
    assert out == json.loads((EXPECTED / "controls.json").read_text())
    print("Checked", len(out), "controls including two known false alarms.")


if __name__ == "__main__":
    check()
