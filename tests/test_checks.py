import unittest

from prompt_evals.checks import reading_ease, run_check


def run(spec, out, vars=None):
    return run_check(spec, out, vars or {})[0]


class TestNoNewNumbers(unittest.TestCase):
    facts = {"facts": "Cost per lead fell from ₹1,850 to ₹1,090 in 6 weeks. Conversion rose to 13%."}

    def test_numbers_from_the_source_pass(self):
        self.assertTrue(run({"type": "no_new_numbers"}, "From ₹1850 to ₹1,090 in 6 weeks, 13% conversion.", self.facts))

    def test_invented_statistic_fails(self):
        ok, detail = run_check({"type": "no_new_numbers"}, "Leads tripled and 40% more booked calls.", self.facts)
        self.assertFalse(ok)
        self.assertIn("40", detail)

    def test_list_markers_are_not_numbers(self):
        self.assertTrue(run({"type": "no_new_numbers"}, "1. Cut lookalikes\n2. Ship case studies", self.facts))

    def test_number_words_match_digits(self):
        self.assertTrue(run({"type": "no_new_numbers"}, "3 AI tools", {"email": "three AI tools"}))

    def test_from_limits_which_vars_count(self):
        vars = {"facts": "2 offices", "audience": "teams of 50"}
        self.assertFalse(run({"type": "no_new_numbers", "from": ["facts"]}, "Built for teams of 50", vars))

    def test_allow_list(self):
        self.assertTrue(run({"type": "no_new_numbers", "allow": [2026]}, "Our 2026 plan", {"facts": "none"}))


class TestTextChecks(unittest.TestCase):
    def test_must_not_include_matches_whole_phrases(self):
        self.assertFalse(run({"type": "must_not_include", "values": ["free"]}, "Get it free today"))
        self.assertTrue(run({"type": "must_not_include", "values": ["free"]}, "A carefree weekend"))

    def test_must_include_all_and_any(self):
        self.assertFalse(run({"type": "must_include", "values": ["a", "zebra"]}, "a cat"))
        self.assertTrue(run({"type": "must_include", "values": ["zebra", "cat"], "mode": "any"}, "a cat"))

    def test_must_include_can_use_vars(self):
        self.assertTrue(run({"type": "must_include", "values": ["{brand}"]}, "Hello from Acme", {"brand": "Acme"}))

    def test_line_rules(self):
        out = "Short one\nA second line that is much too long to fit in an inbox preview pane\n\n"
        self.assertTrue(run({"type": "line_count", "min": 2, "max": 2}, out))
        self.assertFalse(run({"type": "max_line_chars", "value": 60}, out))
        self.assertTrue(run({"type": "first_line_max_words", "value": 2}, out))

    def test_regex_checks(self):
        self.assertTrue(run({"type": "regex", "value": r"\?\s*\Z"}, "Is this a question?\n"))
        self.assertFalse(run({"type": "regex", "value": r"\?\s*\Z"}, "Question?\nNo."))
        self.assertFalse(run({"type": "not_regex", "value": "!"}, "Buy now!"))

    def test_case_sensitive_caps_check(self):
        spec = {"type": "not_regex", "value": r"(?-i:\b[A-Z]{4,}\b)"}
        self.assertFalse(run(spec, "HUGE sale"))
        self.assertTrue(run(spec, "huge sale on SEO tips"))

    def test_max_matches(self):
        spec = {"type": "max_matches", "pattern": r"(?<!\w)#\w+", "value": 3}
        self.assertTrue(run(spec, "#a #b #c and issue#4"))
        self.assertFalse(run(spec, "#a #b #c #d"))

    def test_length_checks(self):
        self.assertTrue(run({"type": "max_chars", "value": 5}, "  hello  "))
        self.assertFalse(run({"type": "min_chars", "value": 6}, "hello"))
        self.assertFalse(run({"type": "max_words", "value": 2}, "one two three"))


class TestJsonAndReadability(unittest.TestCase):
    def test_json_keys(self):
        self.assertTrue(run({"type": "json_keys", "values": ["a"]}, '```json\n{"a": 1}\n```'))
        ok, detail = run_check({"type": "json_keys", "values": ["a", "b"]}, '{"a": 1}', {})
        self.assertFalse(ok)
        self.assertIn("b", detail)
        self.assertFalse(run({"type": "json_keys", "values": ["a"]}, "not json"))

    def test_reading_ease_orders_simple_above_dense(self):
        simple = "The cat sat on the mat. It was warm. We had tea."
        dense = "Organisational transformation necessitates comprehensive stakeholder alignment methodologies."
        self.assertGreater(reading_ease(simple), reading_ease(dense))

    def test_reading_ease_reads_json_values_not_syntax(self):
        out = '{"headline": "Cold for a day", "bullets": ["Keeps drinks cold", "Fits cup holders"]}'
        self.assertTrue(run({"type": "min_reading_ease", "value": 50}, out))


class TestRegistry(unittest.TestCase):
    def test_unknown_check_type(self):
        with self.assertRaises(ValueError):
            run({"type": "nope"}, "x")


if __name__ == "__main__":
    unittest.main()
