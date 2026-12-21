import logging
from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.base import Base
from app.core.config import get_settings

logger = logging.getLogger(__name__)

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    """Lazily initialize and return the SQLAlchemy 2.0 Engine (W-03)."""
    global _engine
    if _engine is None:
        settings = get_settings()
        _engine = create_engine(
            settings.sqlalchemy_url,
            pool_pre_ping=True,
            isolation_level='READ COMMITTED',
            hide_parameters=True,
            connect_args={'options': '-c timezone=UTC'},
        )
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    """Lazily initialize and return the SQLAlchemy sessionmaker (W-03)."""
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=get_engine(),
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )
    return _session_factory


def reset_db_state() -> None:
    """Dispose lazy engine/sessionmaker (intended for clean test isolation)."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


def get_db() -> Generator[Session, None, None]:
    db = get_session_factory()()
    try:
        yield db
    finally:
        db.close()


def check_database_health(db_engine: Engine | None = None) -> tuple[bool, str | None]:
    """Check PostgreSQL connectivity without disclosing raw DB errors or credentials (W-02)."""
    try:
        target_engine = db_engine or get_engine()
        with target_engine.connect() as conn:
            result = conn.execute(text("SELECT 1")).scalar_one()
            if result != 1:
                logger.warning("Database health check returned unexpected probe result")
                return False, "database_probe_failed"
            conn.execute(text("SELECT current_database()")).scalar_one()
        return True, None
    except Exception as exc:  # noqa: BLE001
        # Log only exception class name — never raw message/DSN/credentials.
        logger.warning("Database health check failed (%s)", type(exc).__name__)
        return False, "database_unavailable"


__all__ = [
    "Base",
    "check_database_health",
    "get_db",
    "get_engine",
    "get_session_factory",
    "reset_db_state",
]
