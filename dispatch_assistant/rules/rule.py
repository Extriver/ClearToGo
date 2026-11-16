"""Rule model and rule set.

A rule is a *configurable condition* with full traceability to its source.
Evaluation logic lives in the engine's check modules; each check declares the
rule IDs it implements and reads its parameters from here. That keeps the
values (which come from the OM-A / regulations) out of the code.
"""

from __future__ import annotations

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


class RuleSet:
    """Collection of rules; records which rules were consulted during an assessment."""

    def __init__(self, rules: Iterable[Rule]):
        self._rules: dict[str, Rule] = {r.rule_id: r for r in rules}
        self.used: list[str] = []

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

    def param(self, rule_id: str, key: str, default: Any = None) -> Any:
        rule = self.get(rule_id)
        if rule is None:
            return default
        return rule.parameters.get(key, default)

    def all(self) -> list[Rule]:
        return list(self._rules.values())

    def reset_usage(self) -> None:
        self.used = []
