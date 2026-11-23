"""Operational rule management with audit trail."""

from __future__ import annotations

import json
from datetime import date
from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QLabel, QMessageBox, QPushButton, QSplitter, QTextBrowser, QVBoxLayout, QWidget

from ...core.enums import RuleSourceType, Severity, VerificationStatus
from ... import palette
from ...palette import resolve
from ..widgets import FieldSpec, FormDialog, fill_table, hbox, make_table, page_header

EDIT_FIELDS = [
    FieldSpec("title", "Title", required=True),
    FieldSpec("description", "Description", "multiline"),
    FieldSpec("source_type", "Source type", "choice", choices=[s.value for s in RuleSourceType]),
    FieldSpec("source_document", "Source document"),
    FieldSpec("chapter", "Chapter"),
    FieldSpec("section", "Section"),
    FieldSpec("revision", "Revision"),
    FieldSpec("effective_date", "Effective date (YYYY-MM-DD)"),
    FieldSpec("aircraft_types", "Applicable aircraft types (comma separated, ALL)", "list"),
    FieldSpec("jurisdictions", "Applicable jurisdictions (comma separated, ALL)", "list"),
    FieldSpec("conditions", "Applicability conditions", "multiline"),
    FieldSpec("parameters", "Parameters (JSON)", "multiline",
              tooltip="Values read by the engine check. Must be valid JSON."),
    FieldSpec("severity", "Severity", "choice", choices=[s.value for s in Severity]),
    FieldSpec("verification_status", "Verification status", "choice", choices=[s.value for s in VerificationStatus]),
    FieldSpec("required_information", "Information still required", "multiline"),
    FieldSpec("is_active", "Active", "bool"),
    FieldSpec("notes", "Notes", "multiline"),
    FieldSpec("reason", "Reason for change (audit trail)", "multiline", required=True),
]


def _validate(v: dict, rule_id: str = ""):
    try:
        params = json.loads(v["parameters"] or "{}")
        if not isinstance(params, dict):
            return "Parameters must be a JSON object."
    except json.JSONDecodeError as exc:
        return f"Parameters are not valid JSON: {exc}"
    from ...rules import default_rules
    from ...rules.rule import parameter_problems
    reference = next((r.parameters for r in default_rules() if r.rule_id == rule_id), None)
    problems = parameter_problems(params, reference)  # the same check is enforced when the rule is stored
    if problems:
        return "Parameters: " + "; ".join(problems)
    if v.get("effective_date"):
        try:
            date.fromisoformat(v["effective_date"])
        except ValueError:
            return "Effective date must be YYYY-MM-DD."
    if v["verification_status"] == VerificationStatus.VERIFIED.value:
        if not (v["source_document"] and v["revision"] and (v["chapter"] or v["section"])):
            return ("A rule can only be marked VERIFIED when source document, chapter/section and revision "
                    "are recorded.")
    return None


class RulesPage(QWidget):
    def __init__(self, services, main):
        super().__init__()
        self.services = services
        self.main = main
        self.rules = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(page_header("Operational Rules",
                                  "Configurable conditions used by the assessment engine, each traceable to its "
                                  "source. DEMO rules hold fictional values; PLACEHOLDER rules await OM-A content."))
        self.filter = QComboBox()
        self.filter.addItems(["All"] + [s.value for s in VerificationStatus])
        self.filter.currentTextChanged.connect(lambda _: self.refresh())
        edit = QPushButton("Edit rule…")
        edit.setObjectName("Primary")
        edit.clicked.connect(self._edit)
        lay.addLayout(hbox(QLabel("Verification status"), self.filter, None, edit))
        self.integrity = QLabel("")  # rules changed outside the application (Repository.rule_integrity_issues)
        self.integrity.setWordWrap(True)
        self.integrity.setTextFormat(Qt.TextFormat.PlainText)
        self.integrity.hide()
        lay.addWidget(self.integrity)
        split = QSplitter(Qt.Orientation.Vertical)
        self.table = make_table(["Rule ID", "Title", "Source type", "Category", "Verification", "Active",
                                 "Reference", "Revision", "Implemented by"])
        self.table.itemSelectionChanged.connect(self._show)
        self.table.doubleClicked.connect(self._edit)
        self.detail = QTextBrowser()
        split.addWidget(self.table)
        split.addWidget(self.detail)
        split.setSizes([380, 380])
        lay.addWidget(split, 1)

    def refresh(self) -> None:
        f = self.filter.currentText()
        order = {"OMA": 0, "SYS": 1, "DEMO": 2, "PH": 3}
        self.rules = sorted((r for r in self.services.repo.list_rules() if f == "All" or r.verification_status.value == f),
                            key=lambda r: (order.get(r.rule_id.split("-")[0], 9), r.verification_status.value == "SUPERSEDED",
                                           r.rule_id))
        fill_table(self.table, [[r.rule_id, r.title, r.source_type.value, r.category, r.verification_status.value,
                                 "yes" if r.is_active else "NO", r.reference, r.revision or "-", r.logic_ref]
                                for r in self.rules])
        self.detail.clear()
        issues = self.services.repo.rule_integrity_issues()
        self.integrity.setStyleSheet(f"color:{palette.c('invalid')}; font-weight:600; padding:4px 0;")
        self.integrity.setText("RULE BASE WARNING - changed outside the application, check against the OM-A and save "
                               "the rule again (with a reason) to confirm it:" + chr(10) + chr(10).join(issues))
        self.integrity.setVisible(bool(issues))
        if hasattr(self.main, "refresh_integrity"):  # the top banner follows at once when a rule is confirmed
            self.main.refresh_integrity()

    def _current(self):
        r = self.table.currentRow()
        return self.rules[r] if 0 <= r < len(self.rules) else None

    def _show(self) -> None:
        r = self._current()
        if not r:
            return
        hist = self.services.repo.rule_history(r.rule_id)
        h = [f"<h3>{escape(r.rule_id)} - {escape(r.title)}</h3>",
             f"<p>{escape(r.description)}</p>",
             "<table cellpadding='3'>"]
        for k, v in (("Source type", r.source_type.value), ("Reference", r.reference), ("Revision", r.revision),
                     ("Effective", r.effective_date), ("Aircraft", ", ".join(r.aircraft_types)),
                     ("Jurisdictions", ", ".join(r.jurisdictions)), ("Conditions", r.conditions),
                     ("Severity", r.severity.value), ("Verification", r.verification_status.value),
                     ("Implemented by", r.logic_ref), ("Required information", r.required_information),
                     ("Notes", r.notes)):
            h.append(f"<tr><td style='color:var(--muted);'>{k}</td><td>{escape(str(v or '-'))}</td></tr>")
        h.append("</table><p><b>Parameters</b></p><pre>" + escape(json.dumps(r.parameters, indent=2)) + "</pre>")
        h.append("<p><b>Change history</b></p><ul>")
        for x in hist:
            h.append(f"<li>{x.changed_at:%d %b %Y %H:%MZ} - {escape(x.change_type)}: {escape(x.reason)}</li>")
        h.append("</ul>")
        self.detail.setHtml(resolve("".join(h)))

    def _edit(self) -> None:
        r = self._current()
        if not r:
            QMessageBox.information(self, "Select rule", "Select a rule first.")
            return
        vals = {
            "title": r.title, "description": r.description, "source_type": r.source_type.value,
            "source_document": r.source_document, "chapter": r.chapter, "section": r.section,
            "revision": r.revision, "effective_date": r.effective_date.isoformat() if r.effective_date else "",
            "aircraft_types": r.aircraft_types, "jurisdictions": r.jurisdictions, "conditions": r.conditions,
            "parameters": json.dumps(r.parameters, indent=2), "severity": r.severity.value,
            "verification_status": r.verification_status.value, "required_information": r.required_information,
            "is_active": r.is_active, "notes": r.notes, "reason": "",
        }
        d = FormDialog(f"Edit rule {r.rule_id}", EDIT_FIELDS, vals, self,
                       validator=lambda v: _validate(v, r.rule_id),
                       note="Changes are recorded in the rule history. Only mark a rule VERIFIED after checking it "
                            "against the approved documentation.")
        if not d.exec():
            return
        v = d.result_values
        r.title, r.description = v["title"], v["description"]
        r.source_type = RuleSourceType(v["source_type"])
        r.source_document, r.chapter, r.section, r.revision = (v["source_document"], v["chapter"], v["section"],
                                                               v["revision"])
        r.effective_date = date.fromisoformat(v["effective_date"]) if v["effective_date"] else None
        r.aircraft_types = v["aircraft_types"] or ["ALL"]
        r.jurisdictions = v["jurisdictions"] or ["ALL"]
        r.conditions = v["conditions"]
        r.parameters = json.loads(v["parameters"] or "{}")
        r.severity = Severity(v["severity"])
        r.verification_status = VerificationStatus(v["verification_status"])
        r.required_information = v["required_information"]
        r.is_active = v["is_active"]
        r.notes = v["notes"]
        self.services.repo.update_rule(r, v["reason"])
        self.refresh()
        self.main.status(f"Rule {r.rule_id} updated.")
