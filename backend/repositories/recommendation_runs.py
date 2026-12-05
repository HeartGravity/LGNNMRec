from uuid import UUID

from psycopg import Connection
from psycopg.types.json import Jsonb

from ..schemas.recommendation_runs import RecommendationSnapshot, RunAnalysis


def insert_run(conn: Connection, actor: int, persona: int | None, snapshot: RecommendationSnapshot, analysis: RunAnalysis):
    conn.execute('''
        INSERT INTO lightgnn.recommendation_runs (run_id, app_user_id, persona_app_user_id, snapshot, analysis)
        VALUES (%s, %s, %s, %s, %s)
    ''', (analysis.result.run_id, actor, persona, Jsonb(snapshot.model_dump(mode='json')), Jsonb(analysis.model_dump(mode='json'))))


def list_runs(conn: Connection, actor: int, persona: int | None, limit: int, offset: int) -> tuple[list[dict], int]:
    total = conn.execute('''
        SELECT count(*) AS total FROM lightgnn.recommendation_runs
        WHERE app_user_id = %s AND persona_app_user_id IS NOT DISTINCT FROM %s
    ''', (actor, persona)).fetchone()['total']
    rows = conn.execute('''
        SELECT run_id, created_at, analysis #>> '{result,strategy}' AS strategy,
               analysis #>> '{model,key}' AS model_key,
               (analysis #>> '{result,candidate_count}')::integer AS candidate_count,
               (analysis #>> '{timings,execution_ms}')::double precision AS execution_ms
        FROM lightgnn.recommendation_runs
        WHERE app_user_id = %s AND persona_app_user_id IS NOT DISTINCT FROM %s
        ORDER BY created_at DESC, run_id DESC LIMIT %s OFFSET %s
    ''', (actor, persona, limit, offset)).fetchall()
    return rows, total


def find_run(conn: Connection, actor: int, persona: int | None, run_id: UUID) -> dict | None:
    return conn.execute('''
        SELECT run_id, created_at, snapshot, analysis FROM lightgnn.recommendation_runs
        WHERE run_id = %s AND app_user_id = %s AND persona_app_user_id IS NOT DISTINCT FROM %s
    ''', (run_id, actor, persona)).fetchone()
