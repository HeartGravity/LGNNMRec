from psycopg import Connection, sql


def find_dataset_user(conn: Connection, *, user_id: int | None, user_idx: int | None) -> dict | None:
    lookup = "user_id" if user_id is not None else "user_idx"
    return conn.execute(
        sql.SQL("SELECT user_id, user_idx FROM lightgnn.movielens_users WHERE {} = %s")
        .format(sql.Identifier(lookup)),
        (user_id if user_id is not None else user_idx,),
    ).fetchone()


def find_persona_user(conn: Connection, persona_id: int) -> dict | None:
    return conn.execute(
        """
        SELECT u.user_id, u.user_idx
        FROM lightgnn.app_users AS p
        JOIN lightgnn.movielens_users AS u ON u.user_id = p.bound_ml_user_id
        WHERE p.app_user_id = %s AND p.account_type = 'dataset_persona'
        """,
        (persona_id,),
    ).fetchone()


def training_items(conn: Connection, user_id: int) -> list[int]:
    rows = conn.execute(
        """
        SELECT m.item_idx
        FROM lightgnn.ratings AS r
        JOIN lightgnn.movies AS m USING (movie_id)
        WHERE r.user_id = %s AND r.model_split = 'train' AND m.item_idx IS NOT NULL
        """,
        (user_id,),
    )
    return [row["item_idx"] for row in rows]
