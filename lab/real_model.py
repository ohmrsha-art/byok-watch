"""Optional same-process rotation test using a local llama.cpp model on loopback."""

import hashlib
import json
import secrets
import sys
import tempfile
from pathlib import Path

import httpx
from openai import APIStatusError, OpenAI

from byok_watch import Probe

from .llama_fixture import DIGEST, MODEL, chat, server
from .run import OUT


def test(path):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError("Supply the pinned tiny stories15M GGUF")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        (root / (MODEL + ".gguf")).write_bytes(data)
        with server(root, "single") as (port, current), httpx.Client(trust_env=False) as http:
            events, statuses = [], []
            http.event_hooks["response"].append(lambda r: statuses.append(r.status_code))
            probe = Probe(events.append)
            probe.attach(http)
            prefs = {"api_key": current}

            def connect():
                return OpenAI(
                    base_url=f"http://127.0.0.1:{port}/v1",
                    api_key=prefs["api_key"],
                    max_retries=0,
                    http_client=http,
                )

            def send(client):
                with probe.operation(prefs):
                    result = client.chat.completions.create(**chat(MODEL))
                    assert result.choices[0].message.content

            pooled = connect()
            send(pooled)
            prefs["api_key"] = secrets.token_hex(16)
            send(pooled)
            try:
                send(connect())
            except APIStatusError as exc:
                assert exc.status_code == 401
            assert statuses == [200, 200, 401], statuses
            assert [e.code for e in events] == ["credential_source", "auth"]
            prefs["api_key"] = current
            send(connect())
            assert len(events) == 2 and statuses[-1] == 200
            result = dict(
                engine="llama-server",
                model_sha256=DIGEST,
                statuses=statuses,
                alerts=[e.code for e in events],
                restored_clean=True,
            )
    OUT.mkdir(exist_ok=True, parents=True)
    (OUT / "llama.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result)


if __name__ == "__main__":
    test(Path(sys.argv[1]))
