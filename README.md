# BYOK Watch

**Find out when an LLM request stops matching the settings your user chose.**

A user selects medium reasoning effort. The adapter sends high. Both calls return HTTP 200.

```text
HTTP 200  selected=medium  sent=high    reasoning_effort_changed
HTTP 200  selected=medium  sent=medium  no finding
Compare the configured request options with the serialized provider payload.
```

BYOK Watch is a small Python library for applications that let users bring their own API key (BYOK). It observes existing HTTPX calls and suggests where to investigate. Everything runs in your process. The probe sends no telemetry, retries or extra provider requests.

**Alpha** · Python 3.10+ · Synchronous HTTPX 0.28 · [MIT](LICENSE)

[Examples](examples/README.md) · [API and data handling](docs/integration.md) · [100-issue benchmark](benchmark/README.md) · [Contributing](CONTRIBUTING.md)

## Try it without an API key

From the repository root, run the [example above](examples/quickstart.py) against an in-memory HTTP transport.

```sh
uv sync --locked
uv run python -m examples.quickstart
```

Prefer pip? In an activated virtual environment, run `python -m pip install .` and then `python -m examples.quickstart`. Only the development examples and replay suite need the OpenAI client. The install commands use this checkout.

## Observe an existing client

Create one probe per user and provider profile. Attach it to the synchronous HTTPX client that actually makes the request. Wrap the call with the settings selected **before** an adapter translates them.

```python
from byok_watch import Finding, Probe


def on_finding(event: Finding) -> None:
    print(event.evidence, event.action)


probe = Probe(on_finding)
detach = probe.attach(http_client)

with probe.operation(current_settings):
    response = http_client.post(endpoint, json=provider_payload)

# Call detach() when retiring this client.
```

`current_settings` can be a dictionary or an object. Pass just the fields you want to compare. For example, `{"reasoning_effort": "medium"}` is enough for the example above. With the OpenAI Python client, supply the same `http_client` to `OpenAI(...)` and keep stream iteration inside the context.

| What went wrong | What the probe needs | Runnable example |
|---|---|---|
| A request silently overrides a selected option | The selection and outgoing JSON | [Reasoning effort](examples/quickstart.py) |
| An open chat still uses the old key after rotation | The current key and outgoing authentication header | [Cached client](examples/rotation.py) |
| The parser fails on a usage-only event after delivering text | The stream and an exception crossing the context | [Streaming](examples/streaming.py) |
| The Responses adapter sends a different setting | The HTTPX client underlying the OpenAI SDK | [OpenAI client](examples/openai_client.py) |

**Treat findings as suggestions.** Intentional key delegation and application-imposed limits can also produce mismatches. Keep probes separate across tenants. Credential comparisons read keys locally. The emitted event contains fixed labels and an optional HTTP status. See [what the observer reads and retains](docs/integration.md#data-handling) before adding it to a production path.

## How much does instrumentation help?

We reviewed **100 public GitHub issues** in two groups of 50. In nine cases the frozen rules identified a useful next check beyond basic error handling and two simple routing and catalog comparisons, without relying on source inspection or test fixtures.

We then tested how many of those nine could be diagnosed automatically. The SDK saw live requests and application state. It received no issue text, answer key or hand-encoded diagnostic signals.

| Cumulative access | Correct final advice | Wrong final advice | No advice |
|---|---:|---:|---:|
| HTTP only | 1 | 3 | 5 |
| Also observe the operation through stream completion | 2 | 3 | 4 |
| Also supply current settings | **5** | 1 | 3 |
| Also instrument startup and credential resolution | **7** | 1 | 1 |

Two replays exercised original upstream Python methods before and after fixes. Seven reproduced behavior locally. The cases were selected for known opportunities, so these numbers cannot estimate production accuracy. One useful warning was followed by generic advice and counted as a miss. All nine healthy counterparts stayed quiet. Two additional controls produced false alarms.

```sh
# Recompute the 100-issue analysis with just the Python standard library.
python3 benchmark/run.py

# Exercise the SDK offline after the development dependencies are installed.
uv run --locked python -m pytest
```

Read the [selection and scoring method](benchmark/README.md) or inspect [each replay and its limitations](lab/README.md).

## Contribute

A small reproduction of a misleading alert or an unexpected silence is especially useful. Start with [the contributor guide](CONTRIBUTING.md). Use generated credentials and synthetic messages. Report sensitive issues [privately](SECURITY.md).
