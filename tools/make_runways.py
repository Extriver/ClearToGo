"""Rebuild the bundled resources/runways.csv from a downloaded OurAirports runways.csv (public domain).

    python tools/make_runways.py <downloaded runways.csv>

Developer tool. In the application, Settings > 'Import runway records' does the same for one computer
(data/runway_ref.py, rule OPR-RWY-001).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dispatch_assistant.data.geodata import RES, airport_icaos  # noqa: E402
from dispatch_assistant.data.runway_ref import convert, write  # noqa: E402


def main(src: str) -> None:
    rows = convert(Path(src).read_text(encoding="utf-8-sig"), airport_icaos())
    write(rows, RES / "runways.csv")
    print(f"{len(rows)} runway directions, {len({r[0] for r in rows})} airports -> {RES / 'runways.csv'}")


if __name__ == "__main__":
    main(sys.argv[1])
