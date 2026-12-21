from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Shared SQLAlchemy DeclarativeBase detached from engine initialization (W-03)."""
