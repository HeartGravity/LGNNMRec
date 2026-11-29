GRANT SELECT (
    log_id, source, model_key, device_name, cold_load_ms,
    inference_latency_ms, peak_rss_mb, top20_jaccard, payload, created_at
) ON lightgnn.benchmark_logs TO lightgnn_app;
