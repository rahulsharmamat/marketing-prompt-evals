"""The live provider, tested against a stand-in SDK so no key or network is needed."""
import sys
import types
import unittest
from types import SimpleNamespace as NS

from prompt_evals.providers import DEFAULT_MODEL, AnthropicProvider, ProviderError
from prompt_evals.suite import Case, Suite


class FakeMessages:
    def __init__(self, response):
        self.response, self.calls = response, []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


def install_fake_sdk(response):
    messages = FakeMessages(response)
    mod = types.ModuleType("anthropic")
    mod.Anthropic = lambda: NS(messages=messages)
    sys.modules["anthropic"] = mod
    return messages


class TestAnthropicProvider(unittest.TestCase):
    suite = Suite(name="s", prompt="Write about {topic}", system="Be plain.", cases=[])
    case = Case(id="c", vars={"topic": "cats"})

    def tearDown(self):
        sys.modules.pop("anthropic", None)

    def test_sends_prompt_and_joins_text_blocks(self):
        resp = NS(stop_reason="end_turn", content=[NS(type="thinking", thinking=""), NS(type="text", text="Cats "), NS(type="text", text="nap.")])
        messages = install_fake_sdk(resp)
        out = AnthropicProvider(self.suite).generate(self.suite, self.case)
        self.assertEqual(out, "Cats nap.")
        call = messages.calls[0]
        self.assertEqual(call["model"], DEFAULT_MODEL)
        self.assertEqual(call["system"], "Be plain.")
        self.assertEqual(call["messages"], [{"role": "user", "content": "Write about cats"}])

    def test_refusal_is_an_error_not_an_empty_pass(self):
        install_fake_sdk(NS(stop_reason="refusal", content=[]))
        with self.assertRaisesRegex(ProviderError, "declined"):
            AnthropicProvider(self.suite).generate(self.suite, self.case)

    def test_truncated_output_is_an_error(self):
        install_fake_sdk(NS(stop_reason="max_tokens", content=[NS(type="text", text="Cats")]))
        with self.assertRaisesRegex(ProviderError, "cut off"):
            AnthropicProvider(self.suite).generate(self.suite, self.case)


if __name__ == "__main__":
    unittest.main()
