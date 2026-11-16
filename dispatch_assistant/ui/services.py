"""Application services shared by all UI pages."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from ..data.database import Database
from ..data.demo import seed_reference_data
from ..data.repository import Repository


class Services:
    def __init__(self, db_path: Optional[Path] = None):
        self.db = Database(db_path)
        self.repo = Repository(self.db)
        self.seed_result = seed_reference_data(self.repo)

    @property
    def db_path(self) -> str:
        return str(getattr(self.db, "path", ":memory:"))
