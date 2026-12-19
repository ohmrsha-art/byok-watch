"""Observe the iterator as well as the HTTP call. Uses a loopback chat endpoint."""

import httpx
from openai import OpenAI

from byok_watch import Probe
from lab.provider import MODEL, provider


def main() -> None:
    findings = []
    with provider() as server, httpx.Client(trust_env=False) as http:
        client = OpenAI(api_key=server.key, base_url=server.base + "/v1", http_client=http)
        probe = Probe(findings.append)
        probe.attach(http)

        def consume(skip_usage: bool) -> str:
            chunks = []
            # The scope must include stream consumption for the exception to be visible.
            with probe.operation():
                stream = client.chat.completions.create(
                    model=MODEL, messages=[{"role": "user", "content": "Hello"}], stream=True
                )
                with stream:
                    for chunk in stream:
                        if skip_usage and not chunk.choices:
                            continue
                        chunks.append(chunk.choices[0].delta.content or "")
            return "".join(chunks)

        try:
            consume(skip_usage=False)
        except IndexError:
            print("Parser failed on a usage-only event.")
            print(findings[0].action)
        assert consume(skip_usage=True) == server.reply_text
        assert [event.code for event in findings] == ["stream"]
        print("After the guard, the same stream completed without a new alert.")


if __name__ == "__main__":
    main()
