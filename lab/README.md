# Can a client collect the clues automatically?

The [issue benchmark](../benchmark/README.md) found nine cases where additional observations helped beyond two inexpensive checks. The replay lab tests whether the Python SDK can collect those observations from normal application activity. The SDK never imports the lab or its labels.

## Run the experiments

After `uv sync --locked`, the following commands work offline. Tests use generated credentials and short-lived HTTP servers on IPv4 loopback.

```sh
uv run --no-sync python -m pytest
uv run --no-sync python -m lab.controls
uv run --no-sync python -m lab.measure
```

The tests exercise all seven locally recreated workloads at every integration level. The controls cover observed failures and intentional overrides. The measurement script writes example diffs and interleaved local timing results to `build/lab/`. Timing varies by machine. The [before](fixtures/before.py) and [settings](fixtures/settings.py) fixtures represent a host with one shared HTTPX client. They exclude caller wiring, settings adapters, separate workers, production deployment and UI work.

### Include the two upstream cases

```sh
uv run --no-sync python -m lab.upstream
uv run --no-sync python -m lab.run
```

The first command downloads four public Python source files into the ignored `.sources/` cache, checking each against a pinned SHA-256 digest. The second verifies the digests again, selects specific definitions with Python's AST module and executes those definitions in process. Review [the loader and pins](upstream.py) before running this optional step. This is not a sandbox. The complete upstream packages and their installer scripts are never imported or run. No upstream source files are included in the repository or wheel.

- [VidDigest](https://github.com/meisijiya/VidDigest-v1/commit/4406d317de99d08245ca19af5dc3710f23860f7d) contributes its chat stream and prompt methods, plus the corrected iterator when present. The same local SSE stream goes through the official OpenAI client on both versions.
- [SelfGraph](https://github.com/hydra-db/selfgraph/pull/1253) contributes its settings dataclass, environment merge, provider builder and validation logic. The loader substitutes a private environment mapping and stubs unrelated defaults, error types and checks. The deep tier wraps the original internal builder's return value.

Run `lab.run` again offline after caching the files. It compares ordered events, application outcomes, status sequences and counts against [the saved snapshot](expected/benchmark.json). The test fails on drift.

## What the numbers mean

Each host runs with and without its fault. It runs once with no probe and again for four cumulative access levels. Three identical trials covered 270 workflow executions and 450 HTTP requests. These are repetitions of nine selected cases. The observer added no requests and did not change the checked host outcomes. The extraction logic was designed with knowledge of the targets.

| Access | Final match | Match at any point | Wrong last alert | Silent |
|---|---:|---:|---:|---:|
| HTTPX request and response hooks | 1 | 1 | 3 | 5 |
| Also wrap the operation and stream consumer | 2 | 2 | 3 | 4 |
| Also provide the original settings object | 5 | 6 | 1 | 3 |
| Also observe local launch and resolved configuration | 7 | 8 | 1 | 1 |

The [original plan](plan.md) scores the last nonempty recommendation. The [answer key](answer_key.json) is a subset of the earlier references. No normalized signals, case IDs or desired outcomes are sent to the probe. All nine healthy counterparts were quiet. Two [additional controls](expected/controls.json) generated false alarms from intentional delegation and cost policy.

| Issue | First level with correct final advice | What the test established |
|---|---|---|
| [Kodus #2267](https://github.com/kodustech/kodus-ai/issues/2267) | Settings | A later successful call silently dropped the off setting after a rejected request. |
| [Obsidian Copilot #3837](https://github.com/logancyang/obsidian-copilot/issues/3837) | Settings | A second client chose a different key. Both clients must be visible. |
| [VidDigest #65](https://github.com/meisijiya/VidDigest-v1/issues/65) | Operation | A parser failed after valid stream content on a usage-only frame. |
| [Obsidian Copilot #3641](https://github.com/logancyang/obsidian-copilot/issues/3641) | HTTP | A populated versioned listing followed an empty unversioned one. The host had to try both. |
| [Olivares #326](https://github.com/olivaresai/olivares/issues/326) | Internal hooks | A worker lost its lease before dispatch. The SDK needed a known local phase. |
| [Fusion #3](https://github.com/MntDew1031/fusion/issues/3) | Silent | The prompt also changed. A separate identical-prompt comparison localized the failure to tools. |
| [Antigem #291](https://github.com/antigem/antigem/issues/291) | Settings | A UI choice differed from the outgoing reasoning effort. |
| [SelfGraph #1252](https://github.com/hydra-db/selfgraph/issues/1252) | Internal hooks | A CLI key disappeared during resolution, before the first provider request. |
| [LoopZero #49](https://github.com/getloopscale/loopzero/issues/49) | Miss | An early key mismatch was followed by generic 401 advice on a different session. |

## Optional real inference check

With a POSIX host, llama-server on PATH and the [pinned tiny model](https://huggingface.co/ggml-org/models/blob/499bc8821c6b12b4e53c5bffcb21ec206f212d81/tinyllamas/stories15M-q4_0.gguf) already on disk, run `uv run python -m lab.real_model /path/to/stories15M-q4_0.gguf`. The fixture checks the model digest and launches an offline CPU server on loopback with a temporary key. [The recorded run](expected/llama.json) used llama.cpp build 8980. It reproduced the rotation alert order and verified recovery after restoring the correct key. The model and executable are outside the distribution.
