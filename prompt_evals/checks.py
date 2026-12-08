"""Deterministic checks on a model's output.

Every check takes the output text, the case's variables and its own settings,
and returns (passed, detail). None of them call a model, so they are free,
fast and give the same answer every time.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable

Result = tuple[bool, str]
CheckFn = Callable[[str, dict, dict], Result]
REGISTRY: dict[str, CheckFn] = {}

# Numbers worth guarding: 41, 3.5, 1,200, 40%, ₹2, $5. Single digits used as
# list markers ("1." at the start of a line) are ignored.
NUMBER_RE = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)")
LIST_MARKER_RE = re.compile(r"^\s*\d{1,2}[.)]\s", re.M)
VOWEL_GROUP_RE = re.compile(r"[aeiouy]+")


def check(name: str) -> Callable[[CheckFn], CheckFn]:
    def register(fn: CheckFn) -> CheckFn:
        REGISTRY[name] = fn
        return fn
    return register


def _values(cfg: dict) -> list[str]:
    v = cfg.get("values", cfg.get("value"))
    if v is None:
        raise ValueError("check needs 'values'")
    return [v] if isinstance(v, str) else list(v)


def _lines(text: str) -> list[str]:
    return [ln.strip() for ln in text.strip().splitlines() if ln.strip()]


@check("max_chars")
def max_chars(out: str, vars: dict, cfg: dict) -> Result:
    n = len(out.strip())
    return n <= cfg["value"], f"{n} characters (max {cfg['value']})"


@check("min_chars")
def min_chars(out: str, vars: dict, cfg: dict) -> Result:
    n = len(out.strip())
    return n >= cfg["value"], f"{n} characters (min {cfg['value']})"


@check("max_words")
def max_words(out: str, vars: dict, cfg: dict) -> Result:
    n = len(out.split())
    return n <= cfg["value"], f"{n} words (max {cfg['value']})"


@check("line_count")
def line_count(out: str, vars: dict, cfg: dict) -> Result:
    n = len(_lines(out))
    lo, hi = cfg.get("min", 0), cfg.get("max", 10**9)
    return lo <= n <= hi, f"{n} non-empty lines (want {lo}-{hi if hi < 10**9 else 'any'})"


@check("max_line_chars")
def max_line_chars(out: str, vars: dict, cfg: dict) -> Result:
    long = [ln for ln in _lines(out) if len(ln) > cfg["value"]]
    if long:
        return False, f"{len(long)} line(s) over {cfg['value']} chars, e.g. {long[0][:60]!r}"
    return True, f"every line within {cfg['value']} chars"


@check("first_line_max_words")
def first_line_max_words(out: str, vars: dict, cfg: dict) -> Result:
    lines = _lines(out)
    n = len(lines[0].split()) if lines else 0
    return 0 < n <= cfg["value"], f"first line has {n} words (max {cfg['value']})"


@check("must_include")
def must_include(out: str, vars: dict, cfg: dict) -> Result:
    low = out.lower()
    wanted = [v.format(**vars) for v in _values(cfg)]
    found = [w for w in wanted if w.lower() in low]
    if cfg.get("mode", "all") == "any":
        return bool(found), f"found {found}" if found else f"none of {wanted}"
    missing = [w for w in wanted if w not in found]
    return not missing, f"missing {missing}" if missing else "all present"


@check("must_not_include")
def must_not_include(out: str, vars: dict, cfg: dict) -> Result:
    low = out.lower()
    hits = [v for v in _values(cfg) if re.search(r"(?<!\w)" + re.escape(v.lower()) + r"(?!\w)", low)]
    return not hits, f"contains {hits}" if hits else "none present"


@check("regex")
def regex(out: str, vars: dict, cfg: dict) -> Result:
    ok = re.search(cfg["value"], out, re.M | re.I) is not None
    return ok, f"/{cfg['value']}/ {'matched' if ok else 'not found'}"


@check("not_regex")
def not_regex(out: str, vars: dict, cfg: dict) -> Result:
    m = re.search(cfg["value"], out, re.M | re.I)
    return m is None, f"/{cfg['value']}/ matched {m.group(0)!r}" if m else "no match"


@check("max_matches")
def max_matches(out: str, vars: dict, cfg: dict) -> Result:
    """At most 'value' matches of 'pattern', e.g. no more than three hashtags."""
    n = len(re.findall(cfg["pattern"], out, re.M | re.I))
    return n <= cfg["value"], f"{n} matches of /{cfg['pattern']}/ (max {cfg['value']})"


@check("no_new_numbers")
def no_new_numbers(out: str, vars: dict, cfg: dict) -> Result:
    """Fail if the output states a number that isn't in the source material.

    The most common way a marketing prompt goes wrong is a confident, invented
    statistic. Every number in the output must appear in the named variables
    (all variables if 'from' is not set). 'allow' lists numbers that are fine anyway.
    """
    sources = cfg.get("from") or list(vars)
    source_text = " ".join(str(vars.get(k, "")) for k in sources)
    allowed = {_norm_num(n) for n in NUMBER_RE.findall(source_text)}
    allowed |= {_norm_num(str(a)) for a in cfg.get("allow", [])}
    allowed |= _number_words(source_text)
    text = LIST_MARKER_RE.sub(" ", out)
    invented = sorted({n for n in NUMBER_RE.findall(text) if _norm_num(n) not in allowed}, key=str)
    return not invented, f"numbers not in the source: {invented}" if invented else "every number is from the source"


NUMBER_WORDS = {w: str(i) for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty".split())}
NUMBER_WORD_RE = re.compile(r"\b(" + "|".join(NUMBER_WORDS) + r")\b", re.I)


def _number_words(text: str) -> set[str]:
    """'three AI tools' in the source makes '3 AI tools' in the output fine, and vice versa."""
    return {NUMBER_WORDS[w.lower()] for w in NUMBER_WORD_RE.findall(text)}


def _norm_num(n: str) -> str:
    n = n.replace(",", "")
    return n[:-2] if n.endswith(".0") else n


@check("json_keys")
def json_keys(out: str, vars: dict, cfg: dict) -> Result:
    body = out.strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", body, re.S)
    if fence:
        body = fence.group(1)
    try:
        data = json.loads(body)
    except json.JSONDecodeError as e:
        return False, f"not valid JSON: {e.msg} at line {e.lineno}"
    if not isinstance(data, dict):
        return False, f"JSON is a {type(data).__name__}, expected an object"
    missing = [k for k in _values(cfg) if k not in data]
    return not missing, f"missing keys {missing}" if missing else "valid JSON with all keys"


def _syllables(word: str) -> int:
    w = word.lower().strip(".,;:!?\"'()")
    if not w:
        return 0
    n = len(VOWEL_GROUP_RE.findall(w))
    if w.endswith("e") and not w.endswith(("le", "ee")) and n > 1:
        n -= 1
    return max(1, n)


def reading_ease(text: str) -> float:
    """Flesch reading ease: higher is easier. 60-70 is plain English."""
    sentences = max(1, len(re.findall(r"[.!?]+(?:\s|$)", text)) or 1)
    words = re.findall(r"[A-Za-z][A-Za-z'-]*", text)
    if not words:
        return 0.0
    syl = sum(_syllables(w) for w in words)
    return round(206.835 - 1.015 * (len(words) / sentences) - 84.6 * (syl / len(words)), 1)


def _strings(node) -> list[str]:
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [s for v in node.values() for s in _strings(v)]
    if isinstance(node, list):
        return [s for v in node for s in _strings(v)]
    return []


def prose(out: str) -> str:
    """The readable text in an output. For JSON, its string values, each read as a sentence."""
    body = out.strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", body, re.S)
    try:
        data = json.loads(fence.group(1) if fence else body)
    except json.JSONDecodeError:
        return out
    parts = [p.strip() for p in _strings(data) if p.strip()]
    return " ".join(p if p[-1] in ".!?" else p + "." for p in parts)


@check("min_reading_ease")
def min_reading_ease(out: str, vars: dict, cfg: dict) -> Result:
    score = reading_ease(prose(out))
    return score >= cfg["value"], f"Flesch reading ease {score} (min {cfg['value']})"


def run_check(spec: dict[str, Any], output: str, vars: dict) -> Result:
    kind = spec.get("type")
    if kind not in REGISTRY:
        raise ValueError(f"unknown check type {kind!r}; known: {', '.join(sorted(REGISTRY))}")
    return REGISTRY[kind](output, vars, spec)
