"""Measurement and reporting conventions shared by the construction checks."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any


def number(value, name="measurement", *, minimum=0, maximum=1_000_000):
    """Reject implicit unit conversion, Boolean numbers and non-finite data."""
    if type(value) not in (int, float) or not minimum <= value <= maximum or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number from {minimum} to {maximum}")
    return float(value)


def length(group, name):
    value = number(group[name], name)
    if value == 0:
        raise ValueError(f"{name} must be positive")
    return value


def flag(group, name):
    if type(group[name]) is not bool:
        raise ValueError(f"{name} must be true or false")
    return group[name]


def choice(group, name, options):
    if group[name] not in options:
        raise ValueError(f"Choose {name} from {', '.join(map(str, options))}")
    return group[name]


def items(value, name, limit=100):
    if not isinstance(value, list) or len(value) > limit:
        raise ValueError(f"{name} must be a list of up to {limit} entries")
    return value


@dataclass
class Audit:
    gate: str
    checks: list[dict] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def check(self, code, target, ok, observed, threshold, message):
        self.checks.append(dict(code=code, target=target, passed=bool(ok),
                                observed=observed, threshold=threshold, message=message))

    def minimum(self, code, target, value, limit, message):
        self.check(code, target, value >= limit - 1e-9, value, limit, message)

    def between(self, code, target, value, low, high, message):
        self.check(code, target, low - 1e-9 <= value <= high + 1e-9, value, [low, high], message)

    def report(self, **extra):
        violations = [c for c in self.checks if not c["passed"]]
        status = "CLASH" if violations else "PASS"
        if any(c["code"] == "INVALID_SPEC" for c in violations):
            status = "INVALID_SPEC"
        return dict(gate=self.gate, passed=not violations, status=status,
                    checks=self.checks, violations=violations, violation_count=len(violations),
                    warnings=self.warnings, metrics=self.metrics, **extra)


def audit(gate, spec, evaluate):
    """Fail closed, retaining checks already run and returning JSON-safe values."""
    result = Audit(gate)
    try:
        if not isinstance(spec, dict):
            raise ValueError("Expected a JSON measurement object")
        return result.report(**evaluate(spec, result))
    except (ValueError, KeyError, TypeError, IndexError, ArithmeticError, AttributeError) as exc:
        message = f"Missing measurement {exc}" if isinstance(exc, KeyError) else str(exc)
        result.check("INVALID_SPEC", gate, False, None, "valid measurements", message)
        return result.report()
