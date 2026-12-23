"""Database connection."""

from functools import lru_cache

from sqlalchemy import Engine, create_engine

from aqi.config import get_settings


@lru_cache
def get_engine() -> Engine:
    """Return one shared engine. It connects only when first used."""
    return create_engine(
        get_settings().database_url.get_secret_value(),
        pool_pre_ping=True,
        # Keep every session in UTC. We convert to Asia/Kolkata only for day boundaries.
        connect_args={"options": "-c timezone=utc"},
    )
