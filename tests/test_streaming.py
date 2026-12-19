"""Run a real HTTPX iterator over a deliberately fragmented event stream."""

import httpx
import pytest

from byok_watch import Probe

TEXT = b'data: {"choices":[{"delta":{"content":"hello"}}]}\r\n\r\n'
TAIL = b'data: {"choices":[],"usage":{"total_tokens":2}}\n\ndata: [DONE]\n\n'
URL = "https://example.invalid/v1/chat/completions"


class Frames(httpx.SyncByteStream):
    def __init__(self, payload):
        self.payload = payload
        self.position = 0
        self.closed = 0

    def __iter__(self):
        for b in self.payload:
            self.position += 1
            yield bytes([b])

    def close(self):
        self.closed += 1


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (TEXT + TAIL, ["stream"]),
        (TAIL, []),
        (TEXT, []),
        (b"data: bad\n\n" + TEXT + TAIL, ["stream"]),
    ],
)
def test_streams_stay_lazy_and_exceptions_propagate(body, expected):
    frames = Frames(body)

    def respond(request):
        return httpx.Response(200, stream=frames, headers={"content-type": "text/event-stream"})

    events = []
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        p = Probe(events.append)
        p.attach(client)
        with (
            pytest.raises(IndexError, match="parser"),
            p.operation(),
            client.stream("POST", URL, json={"stream": True}) as response,
        ):
            assert frames.position == 0
            chunks = response.iter_raw()
            assert next(chunks) == body[:1]
            assert frames.position == 1
            assert b"".join(chunks) == body[1:]
            raise IndexError("parser")
    assert frames.closed == 1
    assert [e.code for e in events] == expected


def test_clean_usage_tail_and_later_unrelated_error_are_quiet():
    frames = Frames(TEXT + TAIL)

    def respond(request):
        return httpx.Response(200, stream=frames, headers={"content-type": "text/event-stream"})

    events = []
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        p = Probe(events.append)
        p.attach(client)
        with p.operation():
            assert client.post(URL, json={"stream": True}).content == TEXT + TAIL
        with pytest.raises(IndexError), p.operation():
            raise IndexError
    assert events == []
