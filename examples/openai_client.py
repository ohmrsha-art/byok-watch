"""Try the installed wheel offline with a real SDK call to a local test server."""

import httpx
from openai import OpenAI

from byok_watch import Probe
from lab.provider import MODEL, provider


def main():
    found = []
    with provider() as srv, httpx.Client(trust_env=False) as http:
        preference = {"api_key": srv.key, "reasoning_effort": "medium"}
        probe = Probe(found.append)
        probe.attach(http)
        client = OpenAI(api_key=srv.key, base_url=srv.base + "/v1", http_client=http)
        for selected in ("xhigh", preference["reasoning_effort"]):
            with probe.operation(preference):
                client.responses.create(
                    model=MODEL, input=srv.prompt, reasoning={"effort": selected}
                )
        assert len(found) == 1 and found[0].code == "options"
        print(found[0].evidence, found[0].action)
        print("One mismatch and one clean call. No external traffic.")


if __name__ == "__main__":
    main()
