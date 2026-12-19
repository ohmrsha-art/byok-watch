# Contributing to BYOK Watch

A small reproduction is the easiest way to help. Describe the setting you chose, what the application sent and what you expected the observer to say. Use synthetic messages, dummy keys and a local transport. See [SECURITY.md](SECURITY.md) for sensitive reports.

## Development

Use Python 3.10–3.14 and uv. The lockfile covers both SDK and development dependencies.

```sh
uv sync --locked
uv run --no-sync python -m examples.quickstart
uv run --no-sync python -m pytest --cov --cov-report=term-missing
uv run --no-sync python -m lab.controls
uv run --no-sync python benchmark/run.py
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
```

Tests use in-memory transports or IPv4 loopback. They need no API credentials or downloaded upstream sources. The two opt-in [upstream replays](lab/README.md#include-the-two-upstream-cases) execute selected hash-pinned Python definitions. CI runs that additional job on main pushes and manual runs.

## Changes worth testing

- Pair each new diagnostic with a failing host behavior and a healthy or intentionally overridden case.
- Preserve request counts, response bytes, exception behavior and lazy stream consumption. Never log secrets, response bodies or prompts.
- Keep the callback vocabulary stable. Document when a new check can produce a false alarm.
- Keep the historical benchmark inputs, evaluator and reference rules intact. Do not refresh hashes to clear a failing check. A new rule set needs a separately identified experiment with the previous results preserved.
- Run the commands above and mention the relevant test or reproduction in your pull request.

## Check the package

Start with an empty dist directory. Build both formats, inspect the package contents and run the wheel in a clean environment.

```sh
uv build --no-sources
uv run --no-sync python tests/check_distribution.py
uv run --isolated --no-project --with dist/*.whl python -I examples/quickstart.py
```

The package contains only the SDK, type marker, license and distribution metadata. The benchmark, lab fixtures and source cache stay outside it. There is no automatic publishing step.
