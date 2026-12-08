"""Where outputs come from.

- replay: outputs saved earlier in suites/recordings/<suite>.json. Free, offline,
  and the default, so CI can check the checks without an API key.
- anthropic: calls Claude through the official SDK (pip install anthropic) and
  reads credentials the SDK's usual way (ANTHROPIC_API_KEY or `ant auth login`).
"""
from __future__ import annotations

import json
from pathlib import Path

from .suite import Case, Suite

DEFAULT_MODEL = "claude-opus-5-5"


class ProviderError(RuntimeError):
    pass


def recordings_path(suite: Suite) -> Path:
    base = suite.path.parent if suite.path else Path(".")
    return base / "recordings" / f"{suite.name}.json"


class ReplayProvider:
    name = "replay"

    def __init__(self, suite: Suite):
        path = recordings_path(suite)
        if not path.exists():
            raise ProviderError(f"no recordings at {path}; run once with --provider anthropic --record")
        self.outputs = json.loads(path.read_text(encoding="utf-8"))

    def generate(self, suite: Suite, case: Case) -> str:
        if case.id not in self.outputs:
            raise ProviderError(f"no recorded output for case '{case.id}'")
        return self.outputs[case.id]


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, suite: Suite, model: str = DEFAULT_MODEL, max_tokens: int = 4000):
        try:
            import anthropic
        except ImportError as e:  # optional dependency
            raise ProviderError("the anthropic provider needs: pip install anthropic") from e
        self.client = anthropic.Anthropic()
        self.model = model
        self.max_tokens = max_tokens

    def generate(self, suite: Suite, case: Case) -> str:
        kwargs = dict(
            model=self.model,
            max_tokens=self.max_tokens,
            messages=[{"role": "user", "content": suite.render(case)}],
        )
        if suite.system:
            kwargs["system"] = suite.system
        response = self.client.messages.create(**kwargs)
        if response.stop_reason == "refusal":
            raise ProviderError(f"model declined case '{case.id}'")
        text = "".join(b.text for b in response.content if b.type == "text").strip()
        if response.stop_reason == "max_tokens":
            raise ProviderError(f"output for '{case.id}' was cut off at max_tokens={self.max_tokens}")
        return text


def make_provider(name: str, suite: Suite, model: str | None = None):
    if name == "replay":
        return ReplayProvider(suite)
    if name == "anthropic":
        return AnthropicProvider(suite, model=model or DEFAULT_MODEL)
    raise ProviderError(f"unknown provider {name!r}: use replay or anthropic")
