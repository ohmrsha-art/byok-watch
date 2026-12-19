"""A cached session still sends the previous key after a settings reload."""

import httpx
from openai import OpenAI

from byok_watch import Probe
from lab.provider import MODEL, provider


def main() -> None:
    findings = []
    with provider() as server, httpx.Client(trust_env=False) as http:
        probe = Probe(findings.append)
        probe.attach(http)
        active = {"api_key": server.key}

        def connect() -> OpenAI:
            return OpenAI(base_url=server.base + "/v1", api_key=active["api_key"], http_client=http)

        def chat(client: OpenAI) -> None:
            with probe.operation(active):
                client.chat.completions.create(
                    model=MODEL, messages=[{"role": "user", "content": "Hello"}]
                )

        pooled = connect()
        chat(pooled)
        active["api_key"] = server.alt  # The local provider accepts both keys.
        chat(pooled)
        assert [event.code for event in findings] == ["credential_source"]
        print(findings[0].evidence, findings[0].action)
        chat(connect())
        assert len(findings) == 1
        print("Rebuilding the client picked up the new setting.")


if __name__ == "__main__":
    main()
