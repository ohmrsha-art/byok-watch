"""Two successful HTTP responses. Only the second request honors the user's setting."""

import httpx

from byok_watch import Finding, Probe


def mock_provider(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"output": [{"type": "message"}]})


def main() -> None:
    findings: list[Finding] = []
    probe = Probe(findings.append)
    selected = {"reasoning_effort": "medium"}

    with httpx.Client(transport=httpx.MockTransport(mock_provider)) as client:
        detach = probe.attach(client)
        for effort in ["high", selected["reasoning_effort"]]:
            before = len(findings)
            with probe.operation(selected):
                response = client.post(
                    "https://example.invalid/v1/responses",
                    json={"model": "demo", "input": "Hello", "reasoning": {"effort": effort}},
                )
            label = findings[-1].evidence if len(findings) > before else "no finding"
            print(f"HTTP {response.status_code}  selected=medium  sent={effort:<6}  {label}")

        detach()

    assert [event.code for event in findings] == ["options"]
    print(findings[0].action)


if __name__ == "__main__":
    main()
