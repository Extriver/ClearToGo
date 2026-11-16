"""Database engine and session factory."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

from sqlalchemy import JSON, Boolean, String, Text, create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from ..config import database_path
from .orm import Base


def _sql_default(col) -> Optional[str]:
    if isinstance(col.type, JSON):
        # JSON columns holding mappings are declared with info={"json": "object"}
        return "'{}'" if col.info.get("json") == "object" else "'[]'"
    if isinstance(col.type, Boolean):
        return "0"
    if isinstance(col.type, (String, Text)):
        return "''"
    return None


class Database:
    def __init__(self, path: Optional[Path | str] = None):
        if path == ":memory:":
            url = "sqlite://"
        else:
            self.path = Path(path) if path else database_path()
            url = f"sqlite:///{self.path}"
        self.engine: Engine = create_engine(url, future=True)

        @event.listens_for(self.engine, "connect")
        def _fk_on(dbapi_conn, _):  # pragma: no cover - sqlite pragma
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

        Base.metadata.create_all(self.engine)
        self.migrated_columns = self._add_missing_columns()
        self._factory = sessionmaker(bind=self.engine, expire_on_commit=False, future=True)

    def _add_missing_columns(self) -> list[str]:
        """Additive schema migration: add columns defined in the ORM but missing in an existing DB.

        Never drops or alters existing columns, so existing data is preserved.
        """
        added: list[str] = []
        insp = inspect(self.engine)
        with self.engine.begin() as conn:
            for table in Base.metadata.sorted_tables:
                existing = {c["name"] for c in insp.get_columns(table.name)}
                for col in table.columns:
                    if col.name in existing:
                        continue
                    ctype = col.type.compile(dialect=self.engine.dialect)
                    default = _sql_default(col)
                    ddl = f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {ctype}'
                    if default is not None:
                        ddl += f" DEFAULT {default}"
                    conn.execute(text(ddl))
                    added.append(f"{table.name}.{col.name}")
        return added

    @contextmanager
    def session(self) -> Iterator[Session]:
        s = self._factory()
        try:
            yield s
            s.commit()
        except Exception:
            s.rollback()
            raise
        finally:
            s.close()
