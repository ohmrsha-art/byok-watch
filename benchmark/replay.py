"""Seven minimal synthetic HTTP fixtures inspired by observed issues. All traffic stays on loopback.
These are regression tests written with knowledge of each issue, not reproductions of the host products.
"""

import json
import threading
from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer

from byok_watch.diagnose import basic, diagnose


class Provider(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, data, stream=False):
        body = data.encode() if stream else json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/event-stream" if stream else "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/models":
            return self.reply(200, {"data": []})
        if self.path == "/v1/models":
            return self.reply(
                200,
                {
                    "data": [
                        {
                            "id": "vision",
                            "input_modalities": ["text", "image"],
                            "max_input_tokens": 1000000,
                        },
                        {"id": "local", "max_model_len": 196600},
                    ]
                },
            )
        self.reply(404, {})

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if data.get("credential_slot") == "invalid":
            return self.reply(401, {"error": "authentication required"})
        if data.get("stream"):
            frames = [
                {"choices": [{"delta": {"content": "answer"}}]},
                {"choices": [], "usage": {"total_tokens": 4}},
            ]
            return self.reply(
                200,
                "".join("data: " + json.dumps(x) + "\n\n" for x in frames) + "data: [DONE]\n\n",
                True,
            )
        if (
            data.get("thinking", {}).get("type") == "enabled"
            and "budget_tokens" not in data["thinking"]
        ):
            return self.reply(400, {"error": "missing required field budget_tokens"})
        if "allowed" in data and data["model"] not in data["allowed"]:
            return self.reply(403, {"error": "blocked by policy"})
        self.reply(200, {"choices": [{"message": {"content": "ok"}}]})


@contextmanager
def provider():
    with HTTPServer(("127.0.0.1", 0), Provider) as srv:
        thread = threading.Thread(
            target=srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        thread.start()

        def request(path="/v1/chat/completions", payload=None):
            c = HTTPConnection("127.0.0.1", srv.server_port, timeout=3)
            try:
                c.request(
                    "POST" if payload is not None else "GET",
                    path,
                    body=json.dumps(payload) if payload is not None else None,
                )
                result = c.getresponse()
                content = result.read().decode()
                body = (
                    content
                    if "event-stream" in result.getheader("Content-Type", "")
                    else json.loads(content)
                )
                return result.status, body
            finally:
                c.close()

        try:
            yield request
        finally:
            srv.shutdown()
            thread.join(2)


def trace(request, broken):
    # Simulated host behavior supplies both intended settings and the serialized call.
    intended = {"type": "disabled"}
    first = {"type": "enabled"} if broken else {"type": "enabled", "budget_tokens": 1024}
    status, payload = request(payload={"thinking": first})
    retry = {} if status == 400 else {"thinking": intended}
    request(payload=retry)
    yield (
        "103",
        dict(
            status=status,
            error=payload.get("error", ""),
            configured_option=intended["type"],
            sent_option=retry.get("thinking", {}).get("type", "absent"),
        ),
    )

    checked, _ = request(payload={"credential_slot": "saved"})
    status, payload = request(payload={"credential_slot": "invalid" if broken else "saved"})
    yield "106", dict(check_ok=checked == 200, status=status, error=payload.get("error", ""))

    status, body = request(payload={"stream": True})
    received, failed = False, False
    for event in body.splitlines():
        if not event.startswith("data: ") or event.endswith("[DONE]"):
            continue
        choices = json.loads(event[6:])["choices"]
        if not choices and not broken:
            continue
        try:
            received |= bool(choices[0]["delta"].get("content"))
        except IndexError:
            failed = True
    yield (
        "107",
        dict(
            stream_content=received,
            stream_error=failed,
            error="invalid credential or request failure" if failed else "",
        ),
    )

    _, first_list = request("/models" if broken else "/v1/models")
    _, versioned = request("/v1/models")
    yield (
        "120",
        (
            dict(same_request_changed_only="endpoint", alternate_ok=True)
            if not first_list["data"] and versioned["data"]
            else {}
        ),
    )

    configured = "compatible/local"
    sent = "alternate/local" if broken else configured
    status, payload = request(payload={"allowed": [configured], "model": sent})
    yield (
        "216",
        dict(
            status=status,
            error=payload.get("error", ""),
            configured_route=configured,
            sent_route=sent,
        ),
    )

    _, listing = request("/v1/models")
    vision, local = listing["data"]
    modalities = vision["input_modalities"]
    imported = vision.get("modalities", ["text"]) if broken else modalities
    yield "417", dict(provider_metadata=modalities, imported_metadata=imported)
    actual = local["max_model_len"]
    value = local.get("context_window", 32768) if broken else actual
    yield "418", dict(provider_metadata=actual, imported_metadata=value)


def run():
    results = []
    with provider() as request:
        for broken in (True, False):
            for key, x in trace(request, broken):
                results.append(
                    dict(
                        key=key,
                        kind="failure" if broken else "healthy",
                        basic=basic(x),
                        richer=diagnose(x),
                        observed=x,
                    )
                )
    return results


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
