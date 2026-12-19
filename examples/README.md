# Run the examples

Run these commands from the repository root after `uv sync --locked`. No provider account or real API key is needed. The first example uses an in-memory transport. The other three start a short-lived HTTP server on an ephemeral port on 127.0.0.1 and use the official OpenAI Python client.

| Command | What to watch for |
|---|---|
| `uv run python -m examples.quickstart` | Both calls succeed. The first request changed the user's reasoning setting. |
| `uv run python -m examples.openai_client` | Inject the same HTTPX client into the Responses API adapter. Only the mismatched request emits a finding. |
| `uv run python -m examples.rotation` | Both keys are valid. Only the client created before the rotation uses the wrong one. |
| `uv run python -m examples.streaming` | The first parser indexes an empty choices list. The corrected parser consumes the same stream without an alert. |

Try moving iteration outside `probe.operation()` in [streaming.py](streaming.py). The HTTP exchange is still successful, but the parser exception no longer reaches the observer. This is why the scope belongs around the code consuming the response.

Every example is exercised by [the test suite](../tests/test_examples.py). For host-specific startup or resolver hooks, see the [integration guide](../docs/integration.md).
