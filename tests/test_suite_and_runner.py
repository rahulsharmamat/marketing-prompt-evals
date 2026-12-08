import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from prompt_evals.cli import main
from prompt_evals.runner import run_suite, to_markdown
from prompt_evals.suite import SuiteError, load_suite

ROOT = Path(__file__).resolve().parent.parent

SUITE = """
name = "demo"
prompt = "Write about {topic}"
pass_threshold = 0.5
checks = [{ type = "max_words", value = 5 }]

[[cases]]
id = "short"
vars.topic = "cats"

[[cases]]
id = "long"
vars.topic = "dogs"
checks = [{ type = "must_include", values = ["dogs"] }]
"""


class FakeProvider:
    name = "fake"

    def __init__(self, outputs):
        self.outputs = outputs

    def generate(self, suite, case):
        return self.outputs[case.id]


def write(tmp, text, name="demo.toml"):
    p = Path(tmp) / name
    p.write_text(text, encoding="utf-8")
    return p


class TestLoadSuite(unittest.TestCase):
    def test_loads_and_renders(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = load_suite(write(tmp, SUITE))
            self.assertEqual([c.id for c in s.cases], ["short", "long"])
            self.assertEqual(s.render(s.cases[1]), "Write about dogs")
            self.assertEqual(len(s.checks_for(s.cases[1])), 2)

    def test_missing_vars_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(SuiteError, "missing vars"):
                load_suite(write(tmp, SUITE.replace('vars.topic = "cats"', "")))

    def test_unknown_check_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(SuiteError, "unknown check"):
                load_suite(write(tmp, SUITE.replace("max_words", "max_wordz")))

    def test_duplicate_ids_are_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(SuiteError, "unique"):
                load_suite(write(tmp, SUITE.replace('id = "long"', 'id = "short"')))

    def test_bundled_suites_load(self):
        for path in sorted((ROOT / "suites").glob("*.toml")):
            with self.subTest(path.name):
                self.assertTrue(load_suite(path).cases)


class TestRunner(unittest.TestCase):
    def test_pass_rate_and_threshold(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = load_suite(write(tmp, SUITE))
        r = run_suite(s, FakeProvider({"short": "Cats nap a lot", "long": "Dogs are loyal and they love long walks"}))
        self.assertEqual([c.passed for c in r.cases], [True, False])
        self.assertEqual(r.pass_rate, 0.5)
        self.assertTrue(r.passed)
        md = to_markdown(r)
        self.assertIn("1/2 cases passed", md)
        self.assertIn("`max_words`", md)

    def test_provider_error_fails_the_case(self):
        from prompt_evals.providers import ProviderError

        class Broken(FakeProvider):
            def generate(self, suite, case):
                raise ProviderError("model declined")

        with tempfile.TemporaryDirectory() as tmp:
            s = load_suite(write(tmp, SUITE))
        r = run_suite(s, Broken({}))
        self.assertFalse(r.passed)
        self.assertIn("declined", to_markdown(r))


class TestCli(unittest.TestCase):
    def test_bundled_suites_pass_in_replay(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["run", *map(str, sorted((ROOT / "suites").glob("*.toml")))])
        self.assertEqual(code, 0, out.getvalue() + err.getvalue())
        self.assertIn("saas-onboarding | ❌", out.getvalue())  # the deliberate failure is caught

    def test_failing_suite_exits_1_and_writes_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = write(tmp, SUITE.replace("pass_threshold = 0.5", "pass_threshold = 1.0"))
            rec = Path(tmp) / "recordings"
            rec.mkdir()
            (rec / "demo.json").write_text(json.dumps({"short": "ok", "long": "too many words here about cats"}))
            out_json = Path(tmp) / "r.json"
            with redirect_stdout(io.StringIO()):
                code = main(["run", str(p), "--json", str(out_json)])
            self.assertEqual(code, 1)
            self.assertEqual(json.loads(out_json.read_text())[0]["pass_rate"], 0.5)

    def test_missing_recordings_exit_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            with redirect_stderr(io.StringIO()):
                self.assertEqual(main(["run", str(write(tmp, SUITE))]), 2)


if __name__ == "__main__":
    unittest.main()
