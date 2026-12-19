from contextlib import contextmanager
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker, Session
from ..core import config
from .models import Base


def make_engine(url: str | None = None):
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    url = url or config.DB_URL
    kwargs = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {}
    if url == "sqlite://":
        from sqlalchemy.pool import StaticPool
        kwargs["poolclass"] = StaticPool
    return create_engine(url, **kwargs)


def init_db(engine) -> None:
    Base.metadata.create_all(engine)
    # Safe additive column migration for existing SQLite databases.
    insp = inspect(engine)
    if "document_artifacts" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("document_artifacts")}
        if "document_type" not in cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE document_artifacts ADD COLUMN document_type VARCHAR(60)"))


def make_session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False)


@contextmanager
def session_scope(factory) -> Session:
    s = factory()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()
