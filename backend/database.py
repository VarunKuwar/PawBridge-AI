"""SQLAlchemy database engine, session factory, and partial index initialization."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.config import get_database_url


class Base(DeclarativeBase):
    """Declarative base for all PawBridge AI SQLAlchemy models."""


def _build_engine(db_url: str | None = None) -> Engine:
    url = db_url or get_database_url()
    connect_args = {}
    if url.startswith("sqlite"):
        db_file = url.replace("sqlite:///", "", 1)
        if db_file and db_file != ":memory:":
            Path(db_file).parent.mkdir(parents=True, exist_ok=True)
        connect_args = {"check_same_thread": False, "timeout": 15}

    eng = create_engine(url, connect_args=connect_args, future=True, pool_pre_ping=True)

    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA busy_timeout=10000;")
            cursor.close()

    return eng


engine: Engine = _build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def configure_database(db_url: str) -> None:
    """Reconfigure engine and SessionLocal (useful for isolated tests)."""
    global engine, SessionLocal
    engine.dispose()
    engine = _build_engine(db_url)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db() -> None:
    """Create tables and partial unique indexes enforcing deterministic invariants."""
    from backend import db_models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        # Prevent double-booking of the same active slot
        conn.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_active_slot_booking "
                "ON appointments(slot_id) WHERE status = 'confirmed'"
            )
        )
        # Prevent approving two competing adoption applications for the same pet
        conn.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_approved_pet_application "
                "ON adoption_applications(pet_id) WHERE status = 'approved'"
            )
        )


@contextmanager
def get_db_session() -> Iterator[Session]:
    """Context manager yielding a SQLAlchemy session with safe rollback on error."""
    session = SessionLocal()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Iterator[Session]:
    """FastAPI dependency yielding a database session."""
    with get_db_session() as session:
        yield session
