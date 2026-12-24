from collections.abc import Iterator
from datetime import datetime
from functools import lru_cache
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends
from sqlalchemy import (
    URL,
    DateTime,
    Engine,
    MetaData,
    create_engine,
    func,
    make_url,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from app.core.config import get_settings

# Fixed constraint names, so later migrations can refer to them.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Every table gets an id and created_at."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map = {datetime: DateTime(timezone=True)}

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        default=uuid4,
        server_default=text("gen_random_uuid()"),
        sort_order=-2,
    )
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), sort_order=-1
    )


def database_url() -> URL:
    """DATABASE_URL with our driver, whatever driver the setting names.

    pg8000 is pure Python. Windows Smart App Control blocks the DLL of psycopg.
    """
    url = make_url(get_settings().database_url.get_secret_value())
    return url.set(drivername="postgresql+pg8000")


@lru_cache
def get_engine() -> Engine:
    return create_engine(
        database_url(),
        pool_pre_ping=True,  # Neon closes idle connections
        hide_parameters=True,  # keep resumes and answers out of error messages
    )


def new_session() -> Session:
    """For background work. Endpoints use DbSession instead."""
    return Session(get_engine(), expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """One session per request. Endpoints call commit() themselves."""
    with new_session() as session:
        yield session


DbSession = Annotated[Session, Depends(get_db)]
