
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from backend.config import settings


engine: Engine = create_engine(
    settings.database_url,
    echo=settings.debug,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=10,
    pool_timeout=30,
    pool_recycle=1800,
    connect_args={
        "connect_timeout": 5,
    },
)
