from typing import Annotated

from fastapi import Depends, Request
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from db.import_common import connection_options


def configure_connection(conn: Connection) -> None:
    conn.execute("SET ROLE lightgnn_app")
    conn.execute("SET TIME ZONE 'UTC'")
    conn.commit()


def create_pool(config: dict[str, str]) -> ConnectionPool:
    return ConnectionPool(
        kwargs={
            **connection_options(config),
            "application_name": "lightgnn-backend",
            "row_factory": dict_row,
        },
        configure=configure_connection,
        min_size=1,
        max_size=8,
        timeout=5,
        open=False,
    )


def get_pool(request: Request) -> ConnectionPool:
    return request.app.state.db_pool


DatabasePool = Annotated[ConnectionPool, Depends(get_pool)]


def get_db(pool: DatabasePool):
    with pool.connection() as conn:
        yield conn


Database = Annotated[Connection, Depends(get_db, scope="function")]
