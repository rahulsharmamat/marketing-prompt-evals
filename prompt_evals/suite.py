"""Load an eval suite from a TOML file."""
from __future__ import annotations

import string
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .checks import REGISTRY


@dataclass
class Case:
    id: str
    vars: dict
    checks: list[dict] = field(default_factory=list)


@dataclass
class Suite:
    name: str
    prompt: str
    cases: list[Case]
    system: str = ""
    description: str = ""
    checks: list[dict] = field(default_factory=list)  # applied to every case
    pass_threshold: float = 1.0
    path: Path | None = None

    def render(self, case: Case) -> str:
        return self.prompt.format(**case.vars)

    def checks_for(self, case: Case) -> list[dict]:
        return self.checks + case.checks


class SuiteError(ValueError):
    pass


def _validate_checks(checks: list[dict], where: str) -> None:
    for c in checks:
        if c.get("type") not in REGISTRY:
            raise SuiteError(f"{where}: unknown check type {c.get('type')!r}")


def load_suite(path: str | Path) -> Suite:
    path = Path(path)
    with path.open("rb") as fh:
        data = tomllib.load(fh)
    for key in ("name", "prompt", "cases"):
        if key not in data:
            raise SuiteError(f"{path}: missing '{key}'")
    placeholders = {f for _, f, _, _ in string.Formatter().parse(data["prompt"]) if f}
    suite_checks = data.get("checks", [])
    _validate_checks(suite_checks, str(path))
    cases, seen = [], set()
    for raw in data["cases"]:
        cid = raw.get("id")
        if not cid or cid in seen:
            raise SuiteError(f"{path}: every case needs a unique 'id' (problem: {cid!r})")
        seen.add(cid)
        vars_ = raw.get("vars", {})
        missing = placeholders - set(vars_)
        if missing:
            raise SuiteError(f"{path}: case '{cid}' is missing vars {sorted(missing)}")
        _validate_checks(raw.get("checks", []), f"{path} case '{cid}'")
        cases.append(Case(id=cid, vars=vars_, checks=raw.get("checks", [])))
    threshold = float(data.get("pass_threshold", 1.0))
    if not 0 <= threshold <= 1:
        raise SuiteError(f"{path}: pass_threshold must be between 0 and 1")
    return Suite(
        name=data["name"], prompt=data["prompt"], cases=cases, system=data.get("system", ""),
        description=data.get("description", ""), checks=suite_checks, pass_threshold=threshold, path=path,
    )
