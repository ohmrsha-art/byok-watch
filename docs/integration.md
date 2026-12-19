# Integration guide

BYOK Watch observes synchronous HTTPX requests to OpenAI-compatible endpoints. It recognizes GET paths ending in `/models` and POST paths ending in `/chat/completions` or `/responses`. It does not support `httpx.AsyncClient`, WebSockets or a provider called by an uninstrumented worker.

## Client lifecycle

1. Create `Probe(callback, window_seconds=120)` per user and provider profile. Keep it alive across comparable requests.
2. Call `detach = probe.attach(client)` on the HTTPX client before use. It preserves other hooks. Attaching the same probe twice installs only one pair of hooks. Call `detach()` once the client is no longer used.
3. Use `with probe.operation(preferences):` around one logical operation. A settings object is optional. Context-local state restores the outer operation on exit. Consume any stream inside the context.
4. Let application exceptions propagate out of the scope before handling them. The SDK observes the exception and re-raises it. It does not retry, fix the request or replace the response.

For the official OpenAI client, create or reuse a synchronous HTTPX client and pass it as `http_client`. Keep your existing timeout, proxy and retry policy. If the agent sends its own requests from another process, instrument that process separately.

## Settings

Supply an object or mapping from the host before any adapter changes. Each field is optional.

| Setting | Compared with |
|---|---|
| `api_key` or `llm_api_key` | The outgoing bearer value or `api-key` header. The SDK cannot identify the name of a specific environment variable. |
| `reasoning_effort` | Top-level `reasoning_effort` or nested `reasoning.effort` |
| `thinking.type` | The serialized `thinking.type`, including an omitted field |

Only pass a key if your runtime already has access to it. Omit the key for option-only checks. The client observer still reads authentication headers for pairing requests. A managed gateway that intentionally reissues credentials may need its own comparison policy.

## Optional internal hooks

A provider request cannot explain a failure that prevented dispatch. These hooks require access to the host's startup and configuration code.

```python
with probe.preflight():
    start_local_worker()

with probe.operation(user_settings):
    config = probe.resolved(build_provider_config())
    validate_and_send(config)
```

- Use `preflight()` only around a known local step. An exception before an observed request can produce a local startup finding. Never wrap a remote call or a subprocess that makes its own requests in this block.
- `resolved(config)` returns the same object. It compares the resolved `api_key` with the key selected for the current operation before a validator can discard the configuration. An absent field is ignored. A present but empty key can indicate a lost override.

## Findings

`Finding` is a frozen dataclass. Its `code` is a category such as `options` or `credential_source`. The `action` property provides a human-readable next check. `evidence` names the observation. `baseline` describes what basic error handling would infer. `status` is an HTTP status integer when available.

The callback is synchronous. Keep it short. The SDK suppresses ordinary callback exceptions to avoid interrupting the application. A workflow may produce several alerts. Preserve their order. The most recent one can obscure an earlier, more useful signal. Silence is inconclusive.

| Observation | Requirement or limitation |
|---|---|
| Versioned discovery works | An empty list or 404 from an unversioned path, then a populated versioned list within the comparison window |
| A tool call fails | A comparable successful plain request and an HTTP 400 with tools. A different prompt, model, project, credential or URL can prevent matching. |
| Stream parser fails | A text delta followed by a usage-only frame and an IndexError, TypeError or AttributeError leaving the operation |
| Status or error text | A response that the host actually reads. Some failures produce only generic advice. |

## Data handling

The SDK runs in process. It reads a subset of headers, request JSON, response fragments, selected settings and error text. It may see prompts and keys in memory. It has no diagnostics backend, log writer or extra network calls.

- A random salt per probe keys in-memory digests used for equality comparisons. The comparison cache holds at most 64 timestamped tags. Entries outside the window stop matching but may remain until eviction or probe disposal.
- A response wrapper processes bytes as the application consumes them. It drops its observer callbacks when closed. Close streaming responses even on early exit.
- The observer uses a 64 KiB inspection budget for JSON and a bounded buffer for SSE fragments. Large bodies, encoded streams, uploads, nonstandard authorization and malformed data can reduce coverage. It does not implement a full SSE parser.
- The callback receives fixed labels, an action and optional status. No request bodies, URLs, keys or fingerprints are included. Application logging and HTTP client debug logs are outside this library's control.
- Do not share a probe or its attached clients across tenants. Test intentional overrides before exposing findings to end users. See [security reporting](../SECURITY.md).
