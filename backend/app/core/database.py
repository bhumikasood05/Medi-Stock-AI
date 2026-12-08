"""PostgreSQL database engine, session factory, and health check helpers."""

import os
from typing import Generator, Tuple

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import get_settings, normalize_database_url


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


def build_engine(database_url: str) -> Engine | None:
    """Create a SQLAlchemy engine when a valid database URL is configured."""
    normalized = normalize_database_url(database_url)
    if not normalized:
        return None
    if os.getenv("VERCEL"):
        return create_engine(
            normalized,
            poolclass=NullPool,
        )
    return create_engine(
        normalized,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=5,
        max_overflow=10,
    )


_settings = get_settings()
engine: Engine | None = build_engine(_settings.normalized_database_url)
SessionLocal = (
    sessionmaker(autocommit=False, autoflush=False, bind=engine)
    if engine is not None
    else None
)


def get_db() -> Generator[Session, None, None]:
    """Yield a database session per request and ensure it closes cleanly."""
    if SessionLocal is None:
        raise RuntimeError(
            "Database is not configured. Set DATABASE_URL in backend/.env."
        )
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_database_connection() -> Tuple[str, str]:
    """Safely check PostgreSQL connectivity without exposing credentials.

    Returns:
        A tuple of `(status, detail)` where status is one of:
        `connected`, `not_configured`, or `unavailable`.
    """
    if engine is None:
        return (
            "not_configured",
            "DATABASE_URL is not set in backend/.env.",
        )
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return ("connected", "PostgreSQL connection healthy.")
    except SQLAlchemyError as exc:
        # Return exception class name only so connection strings/passwords never leak.
        return (
            "unavailable",
            f"Database connection failed ({type(exc).__name__}). Check service status and DATABASE_URL.",
        )


def init_db_tables(bind_engine: Engine | None = None) -> None:
    """Create all declared MediStock tables if missing without altering existing data."""
    target_engine = bind_engine or engine
    if target_engine is None:
        raise RuntimeError(
            "Cannot initialize tables because DATABASE_URL is not configured."
        )
    # Import models so Base.metadata registers every table before create_all.
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=target_engine, checkfirst=True)
