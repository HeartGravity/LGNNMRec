from array import array

import numpy as np
from psycopg import Connection


def build_cohort(
    conn: Connection, split: str, sample_users: int | None, seed: int
) -> tuple[dict[str, np.ndarray], dict]:
    eligible = conn.execute(
        """
        SELECT u.user_id, u.user_idx
        FROM lightgnn.movielens_users AS u
        WHERE u.user_idx IS NOT NULL AND EXISTS (
            SELECT 1 FROM lightgnn.ratings AS r
            JOIN lightgnn.movies AS m USING (movie_id)
            WHERE r.user_id = u.user_id AND r.model_split = %s AND m.item_idx IS NOT NULL
        )
        ORDER BY u.user_idx
        """,
        (split,),
    ).fetchall()
    if not eligible:
        raise ValueError(f"No mapped users with relevance labels for split {split}")
    total = len(eligible)
    if sample_users is not None and sample_users < total:
        positions = np.sort(np.random.default_rng(seed).choice(total, sample_users, replace=False))
        selected = [eligible[pos] for pos in positions]
        description = {"mode": "sample", "users": len(selected), "eligible_users": total, "seed": seed}
    else:
        selected = eligible
        description = {"mode": "full", "users": total, "eligible_users": total, "seed": None}

    users = np.array([row["user_idx"] for row in selected], dtype=np.int32)
    train_ptr = np.zeros(len(users) + 1, dtype=np.int64)
    relevant_ptr = np.zeros_like(train_ptr)
    train_items = array("i")
    relevant_items = array("i")
    with conn.cursor(name="evaluation_cohort") as cur:
        cur.itersize = 2048
        cur.execute(
            """
            SELECT u.user_idx,
                   array_agg(m.item_idx ORDER BY m.item_idx) FILTER (WHERE r.model_split = 'train') AS train,
                   array_agg(m.item_idx ORDER BY m.item_idx) FILTER (WHERE r.model_split = %s) AS relevant
            FROM lightgnn.ratings AS r
            JOIN lightgnn.movielens_users AS u USING (user_id)
            JOIN lightgnn.movies AS m USING (movie_id)
            WHERE r.user_id = ANY(%s::integer[]) AND r.model_split IN ('train', %s)
              AND m.item_idx IS NOT NULL
            GROUP BY u.user_idx
            ORDER BY u.user_idx
            """,
            (split, [row["user_id"] for row in selected], split),
        )
        count = 0
        for row in cur:
            if count >= len(users) or row["user_idx"] != users[count] or not row["relevant"]:
                raise ValueError("Selected MovieLens users disagree with the evaluation history")
            train_items.extend(row["train"] or [])
            relevant_items.extend(row["relevant"])
            count += 1
            train_ptr[count] = len(train_items)
            relevant_ptr[count] = len(relevant_items)
    if count != len(users):
        raise ValueError("Evaluation history is missing selected MovieLens users")
    return {
        "users": users, "train_ptr": train_ptr, "relevant_ptr": relevant_ptr,
        "train_items": np.frombuffer(train_items, dtype=np.int32),
        "relevant_items": np.frombuffer(relevant_items, dtype=np.int32),
    }, description
