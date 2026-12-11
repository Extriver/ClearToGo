"""Rule model and rule set.

A rule is a *configurable condition* with full traceability to its source.
Evaluation logic lives in the engine's check modules; each check declares the
rule IDs it implements and reads its parameters from here. That keeps the
values (which come from the OM-A / regulations) out of the code.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Iterable, Optional

from ..core.enums import RuleSourceType, Severity, VerificationStatus


@dataclass
class Rule:
    rule_id: str
    title: str
    description: str
    source_type: RuleSourceType
    category: str
    source_document: str = ""
    chapter: str = ""
    section: str = ""
    revision: str = ""
    aircraft_types: list[str] = field(default_factory=lambda: ["ALL"])
    jurisdictions: list[str] = field(default_factory=lambda: ["ALL"])
    conditions: str = ""  # human-readable applicability conditions
    logic_ref: str = ""  # engine check implementing the rule
    parameters: dict[str, Any] = field(default_factory=dict)
    severity: Severity = Severity.RESTRICTIVE
    effective_date: Optional[date] = None
    verification_status: VerificationStatus = VerificationStatus.PLACEHOLDER
    required_information: str = ""  # what must be supplied before the rule can be implemented
    is_active: bool = True
    notes: str = ""

    @property
    def reference(self) -> str:
        parts = [p for p in (self.source_document, self.chapter, self.section) if p]
        return " / ".join(parts) if parts else "Reference pending"

    @property
    def is_placeholder(self) -> bool:
        return self.verification_status == VerificationStatus.PLACEHOLDER

    def applies_to_aircraft(self, code: str) -> bool:
        return "ALL" in self.aircraft_types or code.upper() in (a.upper() for a in self.aircraft_types)

    def applies_to_jurisdiction(self, jurisdiction: str) -> bool:
        return "ALL" in self.jurisdictions or jurisdiction.upper() in (j.upper() for j in self.jurisdictions)


def clean_parameters(value: Any, path: str = "") -> tuple[Any, list[str]]:
    """(value with every NaN / Infinity replaced by None, paths of the replaced values).

    NaN compares False with everything, so a NaN limit or increment would let every comparison pass (security test
    2026-11-23: a NaN ceiling increment turned an INVALID alternate into VALID). A value that is not a real number
    is a MISSING value (SYS-001), never a limit."""
    if isinstance(value, float) and not math.isfinite(value):
        return None, [path or "(value)"]
    if isinstance(value, dict):
        out, bad = {}, []
        for k, v in value.items():
            out[k], b = clean_parameters(v, f"{path}.{k}" if path else str(k))
            bad += b
        return out, bad
    if isinstance(value, list):
        items = [clean_parameters(v, f"{path}[{i}]") for i, v in enumerate(value)]
        return [v for v, _ in items], [b for _, bs in items for b in bs]
    return value, []


def _kind(v: Any) -> str:
    if v is None:
        return "none"
    if isinstance(v, bool):
        return "true/false"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, str):
        return "text"
    return "list" if isinstance(v, list) else "table" if isinstance(v, dict) else type(v).__name__


def parameter_problems(params: Any, reference: Optional[dict] = None, path: str = "") -> list[str]:
    """Why ``params`` cannot be stored as rule parameters (empty list = acceptable).

    * must be a JSON object; NaN / Infinity are refused anywhere;
    * where the built-in definition of the rule (``reference``) has a value of another kind for the same key
      (number / text / list / table / true-false), the entry is refused - e.g. text where the engine reads a number.
      An empty value (null) is accepted: the engine treats it as missing information."""
    if not path and not isinstance(params, dict):
        return ["Parameters must be a JSON object."]
    out = [f"{p}: NaN / Infinity is not a value" for p in clean_parameters(params, path)[1]] if not path else []
    if isinstance(params, dict) and isinstance(reference, dict):
        for k, v in params.items():
            if k not in reference or v is None or reference[k] is None:
                continue
            here = f"{path}.{k}" if path else str(k)
            if _kind(v) != _kind(reference[k]):
                out.append(f"{here}: {_kind(v)} entered where the rule holds a {_kind(reference[k])}")
            elif isinstance(v, dict):
                out += parameter_problems(v, reference[k], here)
    return out


class MissingRuleValue(Exception):
    """An OM-A / FCOM value a check needs is empty in the rules (a rules file may leave any value empty when the
    airline's OM-A does not give it). The check stops and answers UNKNOWN with this message - never a built-in value
    (SYS-001), never an 'internal error' (complex-airline test 2026-12-11)."""

    def __init__(self, rule_id: str, key: str):
        self.rule_id, self.key = rule_id, key
        super().__init__(f"The OM-A value '{key}' of rule {rule_id} is empty in the OM-A rules - this check cannot be "
                         "completed. Enter the value (Operational Rules page) or import a corrected rules file.")


def need(rule_id: str, table: Any, key: str, default: Any = None, where: str = "") -> Any:
    """A value inside a rule's table (e.g. one row of an alternate table): MissingRuleValue when it is EMPTY,
    ``default`` when the table does not have the key at all (older rules files)."""
    if not isinstance(table, dict) or key not in table:
        return default
    if table[key] is None:
        raise MissingRuleValue(rule_id, f"{where}/{key}" if where else key)
    return table[key]


# rules whose values come from the airline's manuals: an empty value is never replaced by a program default
_MANUAL_RULE_PREFIXES = ("OMA-", "FCOM-")


class RuleSet:
    """Collection of rules; records which rules were consulted during an assessment.

    ``warnings``: integrity problems of the rule base (e.g. a rule changed outside the application). They are
    printed on every assessment made with this rule set."""

    def __init__(self, rules: Iterable[Rule], warnings: Optional[Iterable[str]] = None):
        self._rules: dict[str, Rule] = {r.rule_id: r for r in rules}
        self.used: list[str] = []
        self.warnings: list[str] = list(warnings or [])
        for r in self._rules.values():
            r.parameters, bad = clean_parameters(r.parameters)
            if bad:
                self.warnings.append(f"{r.rule_id}: parameter {', '.join(bad)} is not a number (NaN / Infinity) - "
                                     "treated as missing")

    def __contains__(self, rule_id: str) -> bool:
        return rule_id in self._rules

    def __iter__(self):
        return iter(self._rules.values())

    def __len__(self) -> int:
        return len(self._rules)

    def get(self, rule_id: str) -> Optional[Rule]:
        rule = self._rules.get(rule_id)
        if rule is not None and rule.is_active:
            if rule_id not in self.used:
                self.used.append(rule_id)
            return rule
        return None

    def has_oma_rules(self) -> bool:
        """False when no active OM-A rule exists (installed application before the OM-A rules were imported):
        every result is then UNKNOWN (SYS-001)."""
        return any(rid.startswith("OMA-") and r.is_active for rid, r in self._rules.items())

    def param(self, rule_id: str, key: str, default: Any = None) -> Any:
        """The value of ``key``; ``default`` when the rule or the key does not exist. An OM-A / FCOM value that exists
        but is EMPTY, read by code that expects a number, raises MissingRuleValue (the check answers UNKNOWN)."""
        rule = self.get(rule_id)
        if rule is None:
            return default
        value = rule.parameters.get(key, default)
        if (value is None and key in rule.parameters and isinstance(default, (int, float))
                and not isinstance(default, bool) and rule_id.startswith(_MANUAL_RULE_PREFIXES)):
            raise MissingRuleValue(rule_id, key)
        return value

    def all(self) -> list[Rule]:
        return list(self._rules.values())

    def reset_usage(self) -> None:
        self.used = []
