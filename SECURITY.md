# Security and privacy

BYOK Watch runs inside the process making the request. It can see credentials, inputs, responses and selected settings in memory. Use one probe and one set of attached clients per user and provider profile. Review [data handling](docs/integration.md#data-handling) before use. The alpha has not undergone an independent security review.

## Reporting a concern

Please do not post credentials, real prompts, request bodies, screenshots with account details, or sensitive reproduction steps in public issues or pull requests.

Use **Security → Report a vulnerability** on the repository if private reporting is enabled. If that option is unavailable, request a private contact from a maintainer without describing the vulnerability publicly. Share the affected version and a minimal reproduction using generated test values.

The optional upstream replay executes selected definitions from digest-verified external sources. The standard test suite and the distributable SDK do not download or run those files.
