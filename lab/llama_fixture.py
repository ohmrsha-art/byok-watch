"""Loopback llama-server fixture from the original BYOK proof."""

import contextlib
import http.client
import json
import os
import secrets
import signal
import socket
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryDirectory

MODEL_URL = (
    "https://huggingface.co/ggml-org/models/resolve/"
    "499bc8821c6b12b4e53c5bffcb21ec206f212d81/tinyllamas/stories15M-q4_0.gguf"
)
DIGEST = "66967fbece6dbe97886593fdbb73589584927e29119ec31f08090732d1861739"
MODEL = "local-test"


def request(port, token, path, payload=None):
    client = http.client.HTTPConnection("127.0.0.1", port, timeout=25)
    try:
        client.request(
            "GET" if payload is None else "POST",
            "/v1/" + path,
            body=json.dumps(payload) if payload is not None else None,
            headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
        )
        response = client.getresponse()
        raw = response.read()
        try:
            body = json.loads(raw)
        except ValueError:
            body = {}
        return response.status, body
    finally:
        client.close()


@contextlib.contextmanager
def server(models, mode):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with TemporaryDirectory() as private:
        token = secrets.token_hex(16)
        secret = Path(private) / "key"
        secret.write_text(token + "\n")
        args = [
            "llama-server",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--offline",
            "--no-webui",
            "--no-slots",
            "--api-key-file",
            str(secret),
            "-ngl",
            "0",
            "-t",
            "2",
            "-c",
            "2048",
            "-np",
            "1",
            "--no-warmup",
        ]
        if mode == "router":
            args += ["--models-dir", str(models), "--models-max", "1"]
        else:
            args += ["-m", str(models / (MODEL + ".gguf")), "--alias", MODEL]
            if mode == "embedding-enabled":
                args += ["--embeddings", "--pooling", "mean"]
        proc = subprocess.Popen(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env={"PATH": os.environ["PATH"], "HOME": private},
        )
        try:
            for _ in range(300):
                if proc.poll() is not None:
                    raise RuntimeError(
                        "Server failed to start. Check llama-server build and flags."
                    )
                try:
                    status, body = request(port, token, "models")
                    if status == 200 and any(d.get("id") == MODEL for d in body.get("data", [])):
                        break
                except OSError:
                    pass
                time.sleep(0.1)
            else:
                raise RuntimeError("Server did not become ready")
            yield port, token
        finally:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()


def chat(model):
    return {
        "model": model,
        "messages": [{"role": "user", "content": "Hello"}],
        "max_tokens": 6,
        "temperature": 0,
    }
