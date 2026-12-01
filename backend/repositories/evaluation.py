from psycopg import Connection
from psycopg.types.json import Jsonb

from ..evaluation.metrics import PROTOCOL


def labeled_items(conn: Connection, user_id: int, split: str) -> dict[str, set[int]]:
    result: dict[str, set[int]] = {"train": set(), split: set()}
    rows = conn.execute(
        """
        SELECT m.item_idx, r.model_split
        FROM lightgnn.ratings AS r
        JOIN lightgnn.movies AS m USING (movie_id)
        WHERE r.user_id = %s AND r.model_split IN ('train', %s) AND m.item_idx IS NOT NULL
        """,
        (user_id, split),
    )
    for row in rows:
        result[row["model_split"]].add(row["item_idx"])
    return result


def training_history(conn: Connection, user_id: int, limit: int, offset: int = 0) -> list[dict]:
    return conn.execute(
        """
        SELECT m.item_idx, r.rating, r.rated_at
        FROM lightgnn.ratings AS r
        JOIN lightgnn.movies AS m USING (movie_id)
        WHERE r.user_id = %s AND r.model_split = 'train' AND m.item_idx IS NOT NULL
        ORDER BY r.rated_at DESC, r.movie_id DESC
        LIMIT %s OFFSET %s
        """,
        (user_id, limit, offset),
    ).fetchall()


def evaluation_runs(conn: Connection, split: str, limit: int) -> list[dict]:
    return conn.execute(
        """
        SELECT payload->>'run_id' AS run_id, device_name, max(created_at) AS created_at,
               payload->'cohort' AS cohort, array_agg(model_key ORDER BY model_key) AS model_keys
        FROM lightgnn.benchmark_logs
        WHERE source = 'server_offline' AND payload->>'protocol' = %s AND payload->>'split' = %s
        GROUP BY payload->>'run_id', device_name, payload->'cohort'
        ORDER BY (payload->'cohort'->>'mode' = 'full') DESC NULLS LAST,
                 max(created_at) DESC, payload->>'run_id' DESC
        LIMIT %s
        """,
        (PROTOCOL, split, limit),
    ).fetchall()


def load_run(conn: Connection, split: str, run_id: str) -> list[dict]:
    return conn.execute(
        """
        SELECT model_key, device_name, cold_load_ms, inference_latency_ms, peak_rss_mb, payload, created_at
        FROM lightgnn.benchmark_logs
        WHERE source = 'server_offline' AND payload->>'protocol' = %s
          AND payload->>'split' = %s AND payload->>'run_id' = %s
        ORDER BY model_key
        """,
        (PROTOCOL, split, run_id),
    ).fetchall()


def store_run(conn: Connection, device: str, reports: list[dict]) -> None:
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO lightgnn.benchmark_logs
                (source, model_key, device_name, cold_load_ms, inference_latency_ms, peak_rss_mb, payload)
            VALUES ('server_offline', %s, %s, %s, %s, %s, %s)
            """,
            [
                (report["model_key"], device, report["cold_load_ms"], report["inference_latency_ms"],
                 report["peak_rss_mb"], Jsonb(report["payload"]))
                for report in reports
            ],
        )
