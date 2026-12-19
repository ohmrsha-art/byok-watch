"""Local-only diagnostics for synchronous HTTPX/OpenAI clients."""

from .watch import Finding, Probe

__all__ = ["Finding", "Probe"]
