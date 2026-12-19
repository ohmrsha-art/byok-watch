"""A deterministic OpenAI-compatible service on a random IPv4 loopback port."""

import json
import secrets
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODEL = "lab-model"


class Handler(BaseHTTPRequestHandler):
    disable_nagle_algorithm = True
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def reply(self, code, obj, *, stream=False):
        raw = obj if stream else json.dumps(obj).encode()
        self.server.statuses.append(code)
        self.send_response(code)
        self.send_header("Content-Type", "text/event-stream" if stream else "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/models" and self.server.unversioned_404:
            return self.reply(404, {"error": "Not found"})
        data = [{"id": MODEL, "object": "model", "owned_by": "lab", "created": 1}]
        return self.reply(
            200, {"object": "list", "data": data if self.path == "/v1/models" else []}
        )

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        auth = self.headers.get("Authorization", "")
        if auth not in {"Bearer " + key for key in self.server.valid}:
            return self.reply(401, {"error": {"message": "Authentication required"}})
        if self.path not in ("/v1/chat/completions", "/v1/responses"):
            return self.reply(404, {"error": "Not Found"})
        if req.get("tools") and req.get("parallel_tool_calls") and self.server.reject_parallel:
            return self.reply(400, {"error": {"message": "The model server rejected the request"}})
        thinking = req.get("thinking", {})
        if thinking.get("type") == "enabled" and "budget_tokens" not in thinking:
            return self.reply(
                400, {"error": {"message": "Invalid JSON data: missing field budget_tokens"}}
            )
        if self.path.endswith("/responses"):
            return self.reply(
                200,
                {
                    "object": "response",
                    "id": "resp_1",
                    "created_at": 1,
                    "model": MODEL,
                    "status": "completed",
                    "output": [],
                    "reasoning": req.get("reasoning"),
                },
            )
        base = dict(id="chatcmpl-demo", model=MODEL, created=1)
        if req.get("stream"):
            base["object"] = "chat.completion.chunk"
            chunks = [
                {
                    "choices": [
                        {
                            "index": 0,
                            "delta": {"role": "assistant", "content": self.server.reply_text},
                        }
                    ]
                },
                {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
                {
                    "choices": [],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
                },
            ]
            body = (
                "".join("data: " + json.dumps({**base, **x}) + "\n\n" for x in chunks)
                + "data: [DONE]\n\n"
            )
            return self.reply(200, body.encode(), stream=True)
        tokens = 0 if thinking.get("type") == "disabled" else 12
        return self.reply(
            200,
            dict(
                base,
                object="chat.completion",
                choices=[
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": self.server.reply_text},
                    }
                ],
                usage={"completion_tokens_details": {"reasoning_tokens": tokens}},
            ),
        )


@contextmanager
def provider():
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as srv:
        srv.key = secrets.token_hex(24)
        srv.alt = secrets.token_hex(24)
        srv.valid = {srv.key, srv.alt}
        srv.reply_text = secrets.token_hex(18)
        srv.prompt = secrets.token_hex(18)
        srv.bad = secrets.token_hex(24)
        srv.base = f"http://127.0.0.1:{srv.server_port}"
        srv.statuses = []
        srv.unversioned_404 = False
        srv.reject_parallel = True
        t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.025}, daemon=True)
        t.start()
        try:
            yield srv
        finally:
            srv.shutdown()
            t.join(3)
