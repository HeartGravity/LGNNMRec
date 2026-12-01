from psycopg import Connection, sql

from ..schemas.evaluation import BenchmarkSource


def benchmark_logs(
    conn: Connection, source: BenchmarkSource, model_key: str | None, device: str | None, protocol: str | None,
    page_size: int, offset: int,
) -> tuple[list[dict], int, list[str], list[str]]:
    scope = sql.SQL(" FROM lightgnn.benchmark_logs WHERE source = %s")
    params = (source,)
    if model_key is not None:
        scope += sql.SQL(" AND model_key = %s")
        params += (model_key,)

    facets = conn.execute(sql.SQL("""
        SELECT DISTINCT device_name, NULLIF(payload->>'protocol', '') AS protocol
    """) + scope, params).fetchall()
    devices = sorted({row["device_name"] for row in facets})
    protocols = sorted({row["protocol"] for row in facets if row["protocol"] is not None})
    if device is not None:
        scope += sql.SQL(" AND device_name = %s")
        params += (device,)
    if protocol is not None:
        scope += sql.SQL(" AND payload->>'protocol' = %s")
        params += (protocol,)

    count = conn.execute(sql.SQL("SELECT count(*) AS total") + scope, params).fetchone()["total"]
    rows = conn.execute(sql.SQL("""
        SELECT log_id, model_key, source, device_name, created_at, cold_load_ms,
               inference_latency_ms, peak_rss_mb, top20_jaccard,
               NULLIF(payload->>'protocol', '') AS protocol, payload->>'split' AS split,
               payload->'ranking' AS ranking
    """) + scope + sql.SQL(" ORDER BY created_at DESC, log_id DESC LIMIT %s OFFSET %s"),
        (*params, page_size, offset),
    ).fetchall()
    return rows, count, devices, protocols
