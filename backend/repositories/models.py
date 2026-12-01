from psycopg import Connection


MODEL_COLUMNS = """
    model_key, display_name, stage, version_line, prn_step, gnn_layer, is_online_enabled, is_default,
    emb_preserve_ratio, edge_preserve_ratio, disk_fp16_mb, disk_fp32_mb, mobile_item_sparse_mb,
    recall20, ndcg20, artifact_relpath, metrics_json
"""


def list_models(conn: Connection) -> list[dict]:
    return conn.execute(
        f"SELECT {MODEL_COLUMNS} FROM lightgnn.model_registry ORDER BY is_default DESC, model_key"
    ).fetchall()


def find_model(conn: Connection, model_key: str | None = None) -> dict | None:
    if model_key is None:
        return conn.execute(
            f"SELECT {MODEL_COLUMNS} FROM lightgnn.model_registry WHERE is_default"
        ).fetchone()
    return conn.execute(
        f"SELECT {MODEL_COLUMNS} FROM lightgnn.model_registry WHERE model_key = %s", (model_key,)
    ).fetchone()


def model_catalog_shape(conn: Connection) -> tuple[int, int]:
    row = conn.execute(
        """
        SELECT
            (SELECT count(user_idx) FROM lightgnn.movielens_users) AS n_users,
            (SELECT max(user_idx) FROM lightgnn.movielens_users) AS max_user,
            (SELECT count(item_idx) FROM lightgnn.movies) AS n_items,
            (SELECT max(item_idx) FROM lightgnn.movies) AS max_item
        """
    ).fetchone()
    n_users, n_items = row["n_users"], row["n_items"]
    if row["max_user"] != n_users - 1 or row["max_item"] != n_items - 1:
        raise ValueError("MovieLens user_idx and item_idx must be contiguous and start at zero")
    return n_users, n_items
