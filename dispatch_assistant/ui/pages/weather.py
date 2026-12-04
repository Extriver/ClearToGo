"""METAR / TAF decoder."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QLineEdit,
    QComboBox,
    QDateTimeEdit,
    QFileDialog,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ...parsers.metar import parse_metar
from ...parsers.taf import parse_taf
from ..widgets import hbox, page_header


class WeatherPage(QWidget):
    def __init__(self, services, main):
        super().__init__()
        self.services = services
        self.main = main
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(page_header("Weather",
                                  "Decode METAR/TAF text with the application's deterministic parsers. Paste the "
                                  "reports or import them from a .txt / .pdf file."))
        self.kind = QComboBox()
        self.kind.addItems(["Auto-detect", "METAR", "TAF"])
        self.ref = QDateTimeEdit(QDateTime.currentDateTimeUtc())
        self.ref.setDisplayFormat("dd MMM yyyy HH:mm 'UTC'")
        self.ref.setToolTip("Reference time used to resolve day/time groups (normally the retrieval time).")
        self.win_start = QDateTimeEdit(QDateTime.currentDateTimeUtc())
        self.win_end = QDateTimeEdit(QDateTime.currentDateTimeUtc().addSecs(3 * 3600))
        for w in (self.win_start, self.win_end):
            w.setDisplayFormat("dd MMM HH:mm 'UTC'")
        btn = QPushButton("Decode")
        btn.setObjectName("Primary")
        btn.clicked.connect(self.decode)
        # operator 2026-12-04: import TAFs / METARs from a file (.txt / .pdf with a text layer) - no download here
        imp = QPushButton("Import TAF / METAR file...")
        imp.setToolTip("Load a text or PDF file with TAFs and/or METARs (several airports). Added below what is "
                       "already in the box and decoded. Scanned PDFs (images) cannot be read.")
        imp.clicked.connect(self._import_file)
        clr = QPushButton("Clear")
        clr.clicked.connect(lambda: (self.input.clear(), self.output.clear()))
        lay.addLayout(hbox(QLabel("Type"), self.kind, QLabel("Reference time"), self.ref, None, imp, clr, btn))
        lay.addLayout(hbox(QLabel("TAF window"), self.win_start, QLabel("-"), self.win_end, None))
        # operator 2026-12-04 (rule OPR-WXD-001): latest TAF / METAR downloaded online - decode only, not to a flight
        self.codes = QLineEdit()
        self.codes.setPlaceholderText("ICAO codes, e.g. LLBG KJFK BIKF")
        self.codes.returnPressed.connect(lambda: self.download())
        self.get_taf, self.get_metar = QCheckBox("TAF"), QCheckBox("METAR")
        self.get_taf.setChecked(True)
        self.get_metar.setChecked(True)
        flight = QPushButton("Use flight airports")
        flight.setToolTip("The airports of the flight open in Dispatch Flow.")
        flight.clicked.connect(self.use_flight_airports)
        dl = QPushButton("Download online")
        dl.setToolTip("Latest TAF / METAR of these airports from aviationweather.gov, added below with a source line "
                      "and decoded. Information only - the flight uses the TAF box in Dispatch Flow.")
        dl.clicked.connect(lambda: self.download())
        lay.addLayout(hbox(QLabel("Online"), self.codes, self.get_taf, self.get_metar, flight, dl))
        split = QSplitter(Qt.Orientation.Vertical)
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("Paste one or more METARs / TAFs (several airports allowed)…")
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        split.addWidget(self.input)
        split.addWidget(self.output)
        split.setSizes([180, 520])
        lay.addWidget(split, 1)

    def use_flight_airports(self) -> None:
        page = self.main.page("Dispatch Flow") if hasattr(self.main, "page") else None
        if page is None:
            return
        codes = [page.dep.text().strip().upper()] + [a for a, _r in page._flight_airports()]
        self.codes.setText(" ".join(dict.fromkeys(c for c in codes if len(c) == 4)))

    def download(self, taf_fetcher=None, metar_fetcher=None) -> tuple[list[str], list[str]]:
        """Download the latest TAF / METAR of the typed airports into the box and decode them (OPR-WXD-001).
        Returns (lines added, problems). The fetchers replace the download in tests."""
        from ...online.taf_fetch import fetch_metars, fetch_tafs
        from urllib.parse import urlparse
        codes = list(dict.fromkeys(c for c in re.split(r"[\s,;]+", self.codes.text().upper())
                                   if re.fullmatch(r"[A-Z]{4}", c)))
        if not codes:
            QMessageBox.information(self, "Download TAF / METAR", "Type the ICAO codes of the airports first.")
            return [], []
        rules = self.services.repo.load_ruleset()
        limit = int(rules.param("OPR-WXD-001", "max_airports", 40) or 40)
        timeout = float(rules.param("OPR-WXD-001", "timeout_s", 15) or 15)
        codes = codes[:limit]
        added, problems, blocks = [], [], []
        jobs = []
        if self.get_taf.isChecked():
            jobs.append(("TAF", taf_fetcher or fetch_tafs,
                         rules.param("OPR-WXD-001", "taf_url", "https://aviationweather.gov/api/data/taf")))
        if self.get_metar.isChecked():
            jobs.append(("METAR", metar_fetcher or fetch_metars,
                         rules.param("OPR-WXD-001", "metar_url", "https://aviationweather.gov/api/data/metar")))
        if not jobs:
            QMessageBox.information(self, "Download TAF / METAR", "Tick TAF and / or METAR.")
            return [], []
        for kind, fetch, url in jobs:
            res = fetch(codes, url=url, timeout_s=timeout)
            got = res.tafs if kind == "TAF" else res.metars
            problems += res.errors
            if res.missing:
                problems.append(f"No {kind} online for {', '.join(res.missing)}.")
            if got:
                at = res.fetched_at
                host = urlparse(res.source or url).netloc or "online"
                lines = [got[c] for c in codes if c in got]
                blocks.append(f"-- {kind} downloaded online ({host}) {at:%d%H%M}Z --\n" + "\n".join(lines))
                added += lines
        if blocks:
            cur = self.input.toPlainText().strip()
            new = "\n\n".join(blocks)
            self.input.setPlainText(f"{cur}\n\n{new}" if cur else new)
            self.ref.setDateTime(QDateTime.currentDateTimeUtc())
            self.decode()
        if hasattr(self.main, "status"):
            self.main.status(f"Downloaded {len(added)} report(s)" + (f" - {len(problems)} problem(s)" if problems
                                                                      else "") + ".")
        if problems:
            QMessageBox.warning(self, "Download TAF / METAR", "\n".join(problems))
        return added, problems

    def import_file(self, path: str) -> tuple[int, int]:
        """Add the file's text to the input box and decode it. Returns (TAFs, METARs) recognised.
        Raises OSError / PdfTextError if the file cannot be read."""
        from ...parsers.briefing import _blocks, normalize_briefing
        from .dispatch_flow import DispatchFlowPage
        text = DispatchFlowPage.read_import_file(path).strip()
        if not text:
            return 0, 0
        cur = self.input.toPlainText().strip()
        self.input.setPlainText(f"{cur}\n\n{text}" if cur else text)
        kinds = [k for k, _ in _blocks(normalize_briefing(text))]
        self.decode()
        return kinds.count("TAF"), kinds.count("METAR")

    def _import_file(self) -> None:
        from ...parsers.pdf_text import PdfTextError
        path, _ = QFileDialog.getOpenFileName(self, "Import TAF / METAR", "",
                                              "Weather files (*.txt *.pdf);;All files (*)")
        if not path:
            return
        try:
            n_taf, n_metar = self.import_file(path)
        except (OSError, PdfTextError) as exc:
            QMessageBox.warning(self, "Import TAF / METAR", f"Could not read the file:\n{exc}")
            return
        if hasattr(self.main, "status"):
            self.main.status(f"Imported from {path}: {n_taf} TAF(s), {n_metar} METAR(s) recognised.")
        if n_taf + n_metar == 0:
            QMessageBox.information(self, "Import TAF / METAR", "The file was added to the box, but no TAF or "
                                    "METAR was recognised - check the text.")

    @staticmethod
    def _py(q: QDateTime) -> datetime:
        d, t = q.date(), q.time()
        return datetime(d.year(), d.month(), d.day(), t.hour(), t.minute(), tzinfo=timezone.utc)

    def decode(self) -> None:
        text = self.input.toPlainText().strip()
        if not text:
            return
        from ...parsers.briefing import _blocks
        blocks = [raw for k, raw in _blocks(text) if k in ("METAR", "TAF")]
        if len(blocks) > 1:  # several reports / airports pasted: decode each one
            sections = []
            for raw in blocks:
                sections.append("=" * 90 + "\n" + raw + "\n" + "-" * 90 + "\n" + self._decode_one(raw))
            self.output.setPlainText(f"{len(blocks)} reports decoded\n\n" + "\n\n".join(sections))
            return
        self.output.setPlainText(self._decode_one(blocks[0] if blocks else text))

    def _decode_one(self, text: str) -> str:
        kind = self.kind.currentText()
        if kind == "Auto-detect":
            first = text.split()[0].upper()
            # a TAF has a DDHH/DDHH validity group; a METAR does not
            kind = "TAF" if first == "TAF" or re.search(r"\b\d{4}/\d{4}\b", text) else "METAR"
        ref = self._py(self.ref.dateTime())
        out: list[str] = []
        if kind == "METAR":
            m = parse_metar(text, ref)
            out += m.summary_lines()
            age = m.age_minutes(datetime.now(timezone.utc))
            if age is not None:
                out.append(f"Age now: {age:.0f} min")
            msgs = m.messages
        else:
            t = parse_taf(text, ref)
            out += t.summary_lines()
            ws, we = self._py(self.win_start.dateTime()), self._py(self.win_end.dateTime())
            if we <= ws:
                we = ws + timedelta(hours=1)
            out.append("")
            out.append(f"Periods applicable {ws:%d %H:%MZ} - {we:%d %H:%MZ}:")
            if not t.covers(ws, we):
                out.append("  ! TAF validity does not fully cover this window")
            for p in t.periods_overlapping(ws, we):
                tag = f"{'TEMPORARY' if p.is_temporary else 'PREVAILING'}"
                ceil, known = p.conditions.ceiling
                c = "none" if ceil is None and known else (f"{ceil} ft" if known else "UNKNOWN")
                out.append(f"  {tag:<10} {p.source_label:<12} {p.start:%d/%H%MZ}-{p.end:%d/%H%MZ}  "
                           f"{p.conditions.describe()}  | ceiling {c}")
            msgs = t.messages
        out.append("")
        out.append("Parser messages:" if msgs else "Parser messages: none")
        out += [f"  {m}" for m in msgs]
        return "\n".join(out)
