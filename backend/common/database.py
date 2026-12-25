
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, declarative_base

from backend.common.config import config


Base = declarative_base()

engine = None
SessionLocal = None


def init_database():
    """
    Инициализация подключения к PostgreSQL.
    """

    global engine
    global SessionLocal

    if not config.DATABASE_URL:
        raise RuntimeError(
            "Не задан DATABASE_URL в файле .env"
        )

    if engine is not None:
        return engine

    engine = create_engine(
        config.DATABASE_URL,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        echo=config.DEBUG
    )

    SessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False
    )

    return engine


def check_database():
    """
    Проверка соединения с PostgreSQL.
    """

    if engine is None:
        raise RuntimeError(
            "Подключение к БД ещё не инициализировано"
        )

    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))

    return True


@contextmanager
def get_db_session():
    """
    Контекстный менеджер для работы с БД.
    """

    if SessionLocal is None:
        raise RuntimeError(
            "Сначала необходимо вызвать init_database()"
        )

    session = SessionLocal()

    try:
        yield session
        session.commit()

    except Exception:
        session.rollback()
        raise

    finally:
        session.close()


def close_database():
    """
    Закрытие пула подключений.
    """

    global engine
    global SessionLocal

    if engine is not None:
        engine.dispose()

    engine = None
    SessionLocal = None