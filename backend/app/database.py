"""SQLAlchemy engine/session setup, schema creation and seed users."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import create_engine, event, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import normalize_database_url

# Seed accounts. IDs are fixed so clients (and the X-User-Id header) can rely on them.
SEED_USERS: tuple[tuple[int, str, str], ...] = (
    (1, "alice@ajaia.demo", "Alice"),
    (2, "bob@ajaia.demo", "Bob"),
    (3, "charlie@ajaia.demo", "Charlie"),
)


class Base(DeclarativeBase):
    pass


def utcnow() -> datetime:
    """Current time as a timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def build_engine(database_url: str) -> Engine:
    url = normalize_database_url(database_url)
    kwargs: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        _enable_sqlite_foreign_keys(engine)
    return engine


def _enable_sqlite_foreign_keys(engine: Engine) -> None:
    @event.listens_for(engine, "connect")
    def _set_pragma(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db(engine: Engine, session_factory: sessionmaker[Session]) -> None:
    """Create missing tables and seed users. Safe to run on every startup."""
    from . import models  # noqa: F401  imported so the tables register on Base

    Base.metadata.create_all(engine)
    with session_factory() as session:
        seed_users(session)


def seed_users(session: Session) -> None:
    """Insert missing seed users without touching ones that already exist."""
    from .models import User

    for user_id, email, name in SEED_USERS:
        if session.get(User, user_id) is not None:
            continue
        if session.scalar(select(User).where(User.email == email)) is not None:
            continue
        session.add(User(id=user_id, email=email, name=name))
    session.commit()
