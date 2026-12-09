"""Engine / session management."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from .models import Base


def _sqlite_pragmas(dbapi_conn, _record):
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA foreign_keys=ON")     # enforce FKs (off by default in SQLite)
    cur.execute("PRAGMA journal_mode=WAL")    # readers never block the writer
    cur.execute("PRAGMA synchronous=FULL")    # a committed message survives a crash/restart
    cur.close()


class Database:
    """Owns the engine.  Create ONE per process and share it."""

    def __init__(self, url: str = "sqlite:///chat.db") -> None:
        kwargs: dict = {}
        if url.startswith("sqlite"):
            # check_same_thread=False: the service runs DB calls in worker threads.
            # timeout=30: writers queue up on SQLite's lock instead of failing.
            kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
            if url in ("sqlite://", "sqlite:///:memory:"):
                kwargs["poolclass"] = StaticPool
        self.engine = create_engine(url, **kwargs)
        if url.startswith("sqlite"):
            event.listen(self.engine, "connect", _sqlite_pragmas)
        self._sessionmaker = sessionmaker(self.engine, expire_on_commit=False)
        Base.metadata.create_all(self.engine)

    @contextmanager
    def session(self) -> Iterator[Session]:
        """Commit on success, roll back on error, always close."""
        s = self._sessionmaker()
        try:
            yield s
            s.commit()
        except BaseException:
            s.rollback()
            raise
        finally:
            s.close()

    def close(self) -> None:
        self.engine.dispose()
