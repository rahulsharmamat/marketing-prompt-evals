"""Run a suite and report the results."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

from .checks import run_check
from .providers import ProviderError
from .suite import Suite


@dataclass
class CheckResult:
    type: str
    passed: bool
    detail: str


@dataclass
class CaseResult:
    id: str
    passed: bool
    output: str = ""
    error: str = ""
    checks: list[CheckResult] = field(default_factory=list)


@dataclass
class SuiteResult:
    suite: str
    provider: str
    cases: list[CaseResult]
    pass_threshold: float

    @property
    def pass_rate(self) -> float:
        return sum(c.passed for c in self.cases) / len(self.cases) if self.cases else 0.0

    @property
    def passed(self) -> bool:
        return self.pass_rate >= self.pass_threshold

    def to_json(self) -> str:
        data = asdict(self)
        data.update(pass_rate=round(self.pass_rate, 3), passed=self.passed)
        return json.dumps(data, ensure_ascii=False, indent=2)


def run_suite(suite: Suite, provider) -> SuiteResult:
    results = []
    for case in suite.cases:
        try:
            output = provider.generate(suite, case)
        except ProviderError as e:
            results.append(CaseResult(id=case.id, passed=False, error=str(e)))
            continue
        checks = []
        for spec in suite.checks_for(case):
            ok, detail = run_check(spec, output, case.vars)
            checks.append(CheckResult(type=spec["type"], passed=ok, detail=detail))
        results.append(CaseResult(id=case.id, passed=all(c.passed for c in checks), output=output, checks=checks))
    return SuiteResult(suite=suite.name, provider=provider.name, cases=results, pass_threshold=suite.pass_threshold)


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def to_markdown(result: SuiteResult) -> str:
    n_pass = sum(c.passed for c in result.cases)
    verdict = "PASS" if result.passed else "FAIL"
    lines = [
        f"### {result.suite}: {verdict}",
        "",
        f"{n_pass}/{len(result.cases)} cases passed ({result.pass_rate:.0%}, needs {result.pass_threshold:.0%}). Provider: `{result.provider}`.",
        "",
        "| Case | Result | What failed |",
        "|------|--------|-------------|",
    ]
    for c in result.cases:
        if c.error:
            why = "error: " + c.error
        else:
            why = "; ".join(f"`{k.type}` {k.detail}" for k in c.checks if not k.passed) or "—"
        lines.append(f"| {c.id} | {'✅' if c.passed else '❌'} | {_cell(why)} |")
    return "\n".join(lines) + "\n"
