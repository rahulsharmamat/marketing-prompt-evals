"""Command line: python -m prompt_evals run suites/*.toml"""
from __future__ import annotations

import argparse
import json
import os
import sys

from .providers import ProviderError, make_provider, recordings_path
from .runner import run_suite, to_markdown
from .suite import SuiteError, load_suite


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="prompt_evals", description="Regression tests for marketing prompts.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="run one or more suites")
    run.add_argument("suites", nargs="+", help="suite .toml files")
    run.add_argument("--provider", default="replay", choices=["replay", "anthropic"])
    run.add_argument("--model", help="model id for live providers")
    run.add_argument("--record", action="store_true", help="save live outputs to suites/recordings/ for replay")
    run.add_argument("--json", metavar="FILE", help="also write full results (outputs included) as JSON")
    args = ap.parse_args(argv)

    if args.record and args.provider == "replay":
        ap.error("--record needs a live provider")
    all_ok, reports, payload = True, [], []
    for path in args.suites:
        try:
            suite = load_suite(path)
            provider = make_provider(args.provider, suite, args.model)
        except (SuiteError, ProviderError, OSError) as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
        result = run_suite(suite, provider)
        all_ok &= result.passed
        reports.append(to_markdown(result))
        payload.append(json.loads(result.to_json()))
        if args.record:
            rec = recordings_path(suite)
            rec.parent.mkdir(parents=True, exist_ok=True)
            outputs = {c.id: c.output for c in result.cases if not c.error}
            rec.write_text(json.dumps(outputs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"recorded {len(outputs)} outputs to {rec}", file=sys.stderr)

    report = "\n".join(reports)
    print(report)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(report)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
