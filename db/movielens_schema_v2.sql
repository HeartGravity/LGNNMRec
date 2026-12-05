-- PostgreSQL 16. LightGNN MovieLens-20M 原型系统完整 Schema (v2)
-- 兼容：不可变科研基准层 + 可变应用交互层 + Persona 桥接 + 冷启动 + 轻量化实验看板
BEGIN;

CREATE SCHEMA lightgnn;
CREATE ROLE lightgnn_app NOLOGIN;

-- 不可变科研基准层（MovieLens-20M 原始数据与固定训练索引映射）
CREATE TABLE lightgnn.movielens_users (
    user_id integer PRIMARY KEY CHECK (user_id > 0),
    user_idx integer UNIQUE CHECK (user_idx >= 0)
);

CREATE TABLE lightgnn.movies (
    movie_id integer PRIMARY KEY CHECK (movie_id > 0),
    item_idx integer UNIQUE CHECK (item_idx >= 0),
    title text NOT NULL CHECK (btrim(title) <> ''),
    release_year smallint CHECK (release_year BETWEEN 1870 AND 2100),
    genres text[] NOT NULL DEFAULT ARRAY[]::text[],
    imdb_id text CHECK (imdb_id ~ '^tt[0-9]+$'),
    tmdb_id integer CHECK (tmdb_id > 0),
    resolved_tmdb_id integer CHECK (resolved_tmdb_id > 0),
    CHECK (resolved_tmdb_id IS NULL OR imdb_id IS NOT NULL)
);

-- 支持冷启动题材筛选与片名快速检索
CREATE INDEX movies_genres_gin_idx ON lightgnn.movies USING GIN (genres);

CREATE INDEX movies_in_model_idx ON lightgnn.movies (item_idx)
WHERE
    item_idx IS NOT NULL;

-- 20M 原始评分（严格只读基准，不接受前端直接修改）
CREATE TABLE lightgnn.ratings (
    user_id integer NOT NULL REFERENCES lightgnn.movielens_users (user_id),
    movie_id integer NOT NULL REFERENCES lightgnn.movies (movie_id),
    rating numeric NOT NULL CHECK (
        rating BETWEEN 0.5 AND 5.0
        AND rating * 2 = trunc(rating * 2)
    ),
    rated_at timestamptz NOT NULL,
    model_split text CHECK (
        model_split IS NULL
        OR (
            model_split IN ('train', 'valid', 'test')
            AND rating >= 4.0
        )
    ),
    PRIMARY KEY (user_id, movie_id)
);

CREATE INDEX ratings_user_history_idx ON lightgnn.ratings (
    user_id,
    rated_at DESC,
    movie_id DESC
);

-- 局部索引：加速科研对照模式获取用户的 train 图边与 test 真值（Hit@20）
CREATE INDEX ratings_user_split_idx ON lightgnn.ratings (user_id, model_split)
WHERE
    model_split IS NOT NULL;

-- 预聚合电影统计表（支撑 0 交互冷启动与热门榜，避免扫 20M 行 ratings）
CREATE TABLE lightgnn.movie_stats (
    movie_id integer PRIMARY KEY REFERENCES lightgnn.movies (movie_id) ON DELETE CASCADE,
    rating_count integer NOT NULL DEFAULT 0 CHECK (rating_count >= 0),
    avg_rating numeric(3, 2) CHECK (
        avg_rating BETWEEN 0.50 AND 5.00
    ),
    train_interaction_count integer NOT NULL DEFAULT 0 CHECK (train_interaction_count >= 0),
    test_interaction_count integer NOT NULL DEFAULT 0 CHECK (test_interaction_count >= 0),
    -- 冷启动仅用 train 交互计算，展示用的全量统计单独保留。
    train_popularity_score double precision NOT NULL DEFAULT 0.0
        CHECK (train_popularity_score BETWEEN 0.0 AND 5.0),
    updated_at timestamptz NOT NULL DEFAULT now ()
);

CREATE INDEX movie_stats_popularity_idx ON lightgnn.movie_stats (
    train_popularity_score DESC, train_interaction_count DESC, movie_id
);

-- 全量导入后由管理账号刷新；冷启动热度使用 20 条训练评分作贝叶斯先验。
CREATE PROCEDURE lightgnn.refresh_movie_stats()
LANGUAGE sql
AS $$
    WITH per_movie AS (
        SELECT movie_id,
               count(*) AS rating_count,
               avg(rating) AS avg_rating,
               count(*) FILTER (WHERE model_split = 'train') AS train_count,
               count(*) FILTER (WHERE model_split = 'test') AS test_count,
               sum(rating) FILTER (WHERE model_split = 'train') AS train_sum
        FROM lightgnn.ratings
        GROUP BY movie_id
    ),
    prior AS (
        SELECT sum(train_sum) / NULLIF(sum(train_count), 0) AS train_mean
        FROM per_movie
    )
    INSERT INTO lightgnn.movie_stats (
        movie_id, rating_count, avg_rating, train_interaction_count,
        test_interaction_count, train_popularity_score, updated_at
    )
    SELECT movie.movie_id,
           COALESCE(stats.rating_count, 0),
           stats.avg_rating,
           COALESCE(stats.train_count, 0),
           COALESCE(stats.test_count, 0),
           COALESCE((stats.train_sum + 20 * prior.train_mean) / (stats.train_count + 20), 0),
           now()
    FROM lightgnn.movies AS movie
    LEFT JOIN per_movie AS stats USING (movie_id)
    CROSS JOIN prior
    ON CONFLICT (movie_id) DO UPDATE
    SET rating_count = EXCLUDED.rating_count,
        avg_rating = EXCLUDED.avg_rating,
        train_interaction_count = EXCLUDED.train_interaction_count,
        test_interaction_count = EXCLUDED.test_interaction_count,
        train_popularity_score = EXCLUDED.train_popularity_score,
        updated_at = EXCLUDED.updated_at;
$$;

-- 外部电影元数据缓存层（支持 zh-CN -> en-US -> OMDb 三级回退与断点续抓）
CREATE TABLE lightgnn.movie_metadata (
    provider text NOT NULL CHECK (provider IN ('tmdb', 'omdb')),
    provider_movie_id text NOT NULL,
    language text NOT NULL CHECK (btrim(language) <> ''),
    fetch_status text NOT NULL DEFAULT 'ok' CHECK (
        fetch_status IN ('ok', 'not_found', 'mismatch', 'error')
    ),
    response_imdb_id text CHECK (response_imdb_id ~ '^tt[0-9]+$'),
    title text,
    original_title text,
    overview text,
    release_date date,
    runtime_minutes smallint CHECK (runtime_minutes >= 0),
    directors text[] NOT NULL DEFAULT ARRAY[]::text[],
    cast_names text[] NOT NULL DEFAULT ARRAY[]::text[],
    tmdb_rating numeric(3, 1) CHECK (tmdb_rating BETWEEN 0.0 AND 10.0),
    vote_count integer CHECK (vote_count >= 0),
    poster_path text,
    backdrop_path text,
    poster_url text,
    fetched_at timestamptz NOT NULL DEFAULT now(),
    payload jsonb CHECK (payload IS NULL OR jsonb_typeof(payload) = 'object'),
    PRIMARY KEY (provider, provider_movie_id, language),
    CHECK (
        (provider = 'tmdb' AND provider_movie_id ~ '^[1-9][0-9]*$') OR
        (provider = 'omdb' AND provider_movie_id ~ '^tt[0-9]+$' AND language = 'und')
    ),
    CHECK (
        provider <> 'omdb' OR fetch_status <> 'ok'
        OR (response_imdb_id IS NOT NULL AND response_imdb_id = provider_movie_id)
    )
);

-- 统一电影展示视图：中文优先，简介自动回退 TMDB en-US -> OMDb，并拼接统计信息
CREATE VIEW lightgnn.movie_display AS
SELECT
    movie.movie_id,
    movie.item_idx,
    movie.title AS movielens_title,
    COALESCE(
        NULLIF(trim(tmdb_zh.title), ''),
        NULLIF(trim(tmdb_en.title), ''),
        NULLIF(trim(omdb.title), ''),
        movie.title
    ) AS title,
    COALESCE(
        NULLIF(trim(tmdb_zh.original_title), ''),
        NULLIF(trim(tmdb_en.original_title), ''),
        movie.title
    ) AS original_title,
    movie.release_year,
    movie.genres,
    COALESCE(
        NULLIF(trim(tmdb_zh.overview), ''),
        NULLIF(trim(tmdb_en.overview), ''),
        NULLIF(trim(omdb.overview), '')
    ) AS overview,
    COALESCE(tmdb_zh.release_date, tmdb_en.release_date, omdb.release_date) AS release_date,
    COALESCE(
        NULLIF(tmdb_zh.runtime_minutes, 0),
        NULLIF(tmdb_en.runtime_minutes, 0),
        NULLIF(omdb.runtime_minutes, 0)
    ) AS runtime_minutes,
    CASE
        WHEN cardinality(tmdb_zh.directors) > 0 THEN tmdb_zh.directors
        WHEN cardinality(tmdb_en.directors) > 0 THEN tmdb_en.directors
        ELSE COALESCE(omdb.directors, ARRAY[]::text[])
    END AS directors,
    CASE
        WHEN cardinality(tmdb_zh.cast_names) > 0 THEN tmdb_zh.cast_names
        WHEN cardinality(tmdb_en.cast_names) > 0 THEN tmdb_en.cast_names
        ELSE COALESCE(omdb.cast_names, ARRAY[]::text[])
    END AS cast_names,
    COALESCE(tmdb_zh.tmdb_rating, tmdb_en.tmdb_rating) AS tmdb_rating,
    COALESCE(NULLIF(trim(tmdb_zh.poster_path), ''), NULLIF(trim(tmdb_en.poster_path), '')) AS poster_path,
    COALESCE(NULLIF(trim(tmdb_zh.backdrop_path), ''), NULLIF(trim(tmdb_en.backdrop_path), '')) AS backdrop_path,
    COALESCE(
        NULLIF(trim(tmdb_zh.poster_url), ''),
        NULLIF(trim(tmdb_en.poster_url), ''),
        NULLIF(trim(omdb.poster_url), '')
    ) AS poster_url,
    CASE
        WHEN COALESCE(NULLIF(trim(tmdb_zh.poster_url), ''), NULLIF(trim(tmdb_en.poster_url), '')) IS NOT NULL
        THEN NULLIF(
            NULLIF(trim(omdb.poster_url), ''),
            COALESCE(NULLIF(trim(tmdb_zh.poster_url), ''), NULLIF(trim(tmdb_en.poster_url), ''))
        )
    END AS alternate_poster_url,
    COALESCE(stats.rating_count, 0) AS ml_rating_count,
    stats.avg_rating AS ml_avg_rating,
    COALESCE(stats.train_popularity_score, 0.0) AS popularity_score
FROM lightgnn.movies AS movie
LEFT JOIN lightgnn.movie_stats AS stats
    ON stats.movie_id = movie.movie_id
LEFT JOIN lightgnn.movie_metadata AS tmdb_zh
    ON tmdb_zh.provider = 'tmdb'
    AND tmdb_zh.language = 'zh-CN'
    AND tmdb_zh.fetch_status = 'ok'
    AND tmdb_zh.provider_movie_id = CAST(COALESCE(movie.resolved_tmdb_id, movie.tmdb_id) AS text)
    AND (movie.imdb_id IS NULL OR tmdb_zh.response_imdb_id = movie.imdb_id
         OR (movie.resolved_tmdb_id IS NULL AND tmdb_zh.response_imdb_id IS NULL))
LEFT JOIN lightgnn.movie_metadata AS tmdb_en
    ON tmdb_en.provider = 'tmdb'
    AND tmdb_en.language = 'en-US'
    AND tmdb_en.fetch_status = 'ok'
    AND tmdb_en.provider_movie_id = CAST(COALESCE(movie.resolved_tmdb_id, movie.tmdb_id) AS text)
    AND (movie.imdb_id IS NULL OR tmdb_en.response_imdb_id = movie.imdb_id
         OR (movie.resolved_tmdb_id IS NULL AND tmdb_en.response_imdb_id IS NULL))
LEFT JOIN lightgnn.movie_metadata AS omdb
    ON omdb.provider = 'omdb'
    AND omdb.language = 'und'
    AND omdb.fetch_status = 'ok'
    AND omdb.provider_movie_id = movie.imdb_id;

-- 应用层账号与增量交互（通过 bound_ml_user_id 桥接数据集用户，兼顾冷启动）
CREATE TABLE lightgnn.app_users (
    app_user_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_type text NOT NULL DEFAULT 'registered' CHECK (
        account_type IN ('registered', 'dataset_persona', 'guest')
    ),
    -- 只有管理员创建的预设 Persona 绑定 MovieLens 训练用户。
    bound_ml_user_id integer UNIQUE REFERENCES lightgnn.movielens_users (user_id),
    display_name text NOT NULL CHECK (btrim(display_name) <> ''),
    persona_tag text,        -- 演示账号人设标签，如 '科幻核心影迷 · 高噪声样本'
    persona_desc text,       -- 演示账号说明，供前端账号切换抽屉展示
    -- 冷启动兴趣画像（新用户引导页勾选的题材）
    preferred_genres text[] NOT NULL DEFAULT ARRAY[]::text[],
    onboarding_completed boolean NOT NULL DEFAULT false,
    email text CHECK (email ~ '^[^[:space:]@]+@[^[:space:]@]+$'),
    phone_e164 text CHECK (phone_e164 ~ '^[+][1-9][0-9]{1,14}$'),
    password_hash text CHECK (password_hash IS NULL OR btrim(password_hash) <> ''),
    email_verified_at timestamptz,
    phone_verified_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    -- 普通注册用户必须有联系方式与密码哈希；Persona 用于演示上下文。
    CHECK (
        account_type <> 'registered'
        OR ((email IS NOT NULL OR phone_e164 IS NOT NULL) AND password_hash IS NOT NULL)
    ),
    CHECK ((account_type = 'dataset_persona') = (bound_ml_user_id IS NOT NULL)),
    CHECK (account_type <> 'dataset_persona' OR (
        email IS NULL AND phone_e164 IS NULL AND password_hash IS NULL
    )),
    CHECK (email IS NOT NULL OR email_verified_at IS NULL),
    CHECK (phone_e164 IS NOT NULL OR phone_verified_at IS NULL),
    UNIQUE (phone_e164)
);

CREATE UNIQUE INDEX app_users_email_ci_idx ON lightgnn.app_users (lower(email))
WHERE
    email IS NOT NULL;

CREATE FUNCTION lightgnn.validate_persona_binding()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM lightgnn.movielens_users
        WHERE user_id = NEW.bound_ml_user_id AND user_idx IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'Persona must reference a MovieLens user with a model index'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER app_users_validate_persona_binding
BEFORE INSERT OR UPDATE OF bound_ml_user_id ON lightgnn.app_users
FOR EACH ROW WHEN (NEW.bound_ml_user_id IS NOT NULL)
EXECUTE FUNCTION lightgnn.validate_persona_binding();

-- app_user_id 是实际访问者。persona_app_user_id 为空时是访问者本人的上下文。
-- 同一预设可被多位访问者选择，预设本身不能成为交互的写入主体。
CREATE FUNCTION lightgnn.validate_app_movie_context()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM lightgnn.app_users
        WHERE app_user_id = NEW.app_user_id AND account_type = 'dataset_persona'
    ) THEN
        RAISE EXCEPTION 'A Persona cannot own application interactions'
            USING ERRCODE = '23514';
    END IF;
    IF NEW.persona_app_user_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM lightgnn.app_users
        WHERE app_user_id = NEW.persona_app_user_id AND account_type = 'dataset_persona'
    ) THEN
        RAISE EXCEPTION 'The interaction context must reference a dataset Persona'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TABLE lightgnn.app_movie_views (
    view_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    app_user_id bigint NOT NULL REFERENCES lightgnn.app_users (app_user_id) ON DELETE CASCADE,
    persona_app_user_id bigint REFERENCES lightgnn.app_users (app_user_id),
    movie_id integer NOT NULL REFERENCES lightgnn.movies (movie_id),
    viewed_at timestamptz NOT NULL DEFAULT now (),
    dwell_seconds integer CHECK (dwell_seconds >= 0)
);

CREATE INDEX app_movie_views_history_idx ON lightgnn.app_movie_views (
    app_user_id,
    persona_app_user_id,
    viewed_at DESC,
    view_id DESC
);

CREATE TRIGGER app_movie_views_validate_context
BEFORE INSERT OR UPDATE OF app_user_id, persona_app_user_id ON lightgnn.app_movie_views
FOR EACH ROW EXECUTE FUNCTION lightgnn.validate_app_movie_context();

-- 已看仅记录观影状态；隐藏压制基准记录；不喜欢是负反馈。
CREATE TABLE lightgnn.app_movie_preferences (
    preference_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    app_user_id bigint NOT NULL REFERENCES lightgnn.app_users (app_user_id) ON DELETE CASCADE,
    persona_app_user_id bigint REFERENCES lightgnn.app_users (app_user_id),
    movie_id integer NOT NULL REFERENCES lightgnn.movies (movie_id),
    rating numeric CHECK (
        rating BETWEEN 0.5 AND 5.0
        AND rating * 2 = trunc(rating * 2)
    ),
    is_favorite boolean NOT NULL DEFAULT false,
    is_disliked boolean NOT NULL DEFAULT false,
    watched_at timestamptz,
    is_hidden boolean NOT NULL DEFAULT false,
    updated_at timestamptz NOT NULL DEFAULT now (),
    CONSTRAINT app_movie_preferences_context_key
        UNIQUE NULLS NOT DISTINCT (app_user_id, persona_app_user_id, movie_id),
    CHECK (
        NOT (
            is_favorite
            AND is_disliked
        )
    ),
    CHECK (
        rating IS NOT NULL
        OR is_favorite
        OR is_disliked
        OR watched_at IS NOT NULL
        OR is_hidden
    )
);

CREATE INDEX app_movie_preferences_user_updated_idx ON lightgnn.app_movie_preferences (
    app_user_id, persona_app_user_id, updated_at DESC
);

CREATE TRIGGER app_movie_preferences_validate_context
BEFORE INSERT OR UPDATE OF app_user_id, persona_app_user_id ON lightgnn.app_movie_preferences
FOR EACH ROW EXECUTE FUNCTION lightgnn.validate_app_movie_context();

-- 查询指定访问者在指定 Persona 中看到的历史。空评分沿用基准值；
-- 隐藏标记压制基准行，删除相应覆写即可恢复。调用方须使用当前会话的访问者 ID。
CREATE FUNCTION lightgnn.persona_movie_history(p_app_user_id bigint, p_persona_app_user_id bigint)
RETURNS TABLE (
    movie_id integer, rating numeric, activity_at timestamptz,
    watched_at timestamptz, is_favorite boolean, is_disliked boolean
)
LANGUAGE sql STABLE
AS $$
    WITH context AS (
        SELECT persona.bound_ml_user_id
        FROM lightgnn.app_users AS persona
        CROSS JOIN lightgnn.app_users AS actor
        WHERE persona.app_user_id = p_persona_app_user_id
          AND persona.account_type = 'dataset_persona'
          AND actor.app_user_id = p_app_user_id
          AND actor.account_type <> 'dataset_persona'
    ),
    baselines AS (
        SELECT rated.movie_id, rated.rating, rated.rated_at
        FROM lightgnn.ratings AS rated
        JOIN context ON rated.user_id = context.bound_ml_user_id
    ),
    overrides AS (
        SELECT prefs.*
        FROM lightgnn.app_movie_preferences AS prefs
        CROSS JOIN context
        WHERE prefs.app_user_id = p_app_user_id
          AND prefs.persona_app_user_id = p_persona_app_user_id
    )
    SELECT COALESCE(o.movie_id, b.movie_id), COALESCE(o.rating, b.rating),
           GREATEST(o.updated_at, b.rated_at), o.watched_at,
           COALESCE(o.is_favorite, false), COALESCE(o.is_disliked, false)
    FROM baselines AS b
    FULL JOIN overrides AS o ON b.movie_id = o.movie_id
    WHERE NOT COALESCE(o.is_hidden, false);
$$;

-- 轻量化模型注册表与云/端基准压测日志（承接阶段 1 报告与阶段 5 手机端遥测）
CREATE TABLE lightgnn.model_registry (
    model_key text PRIMARY KEY CHECK (btrim(model_key) <> ''),
    display_name text NOT NULL CHECK (btrim(display_name) <> ''),
    stage text NOT NULL CHECK (stage IN ('teacher', 'mid_teacher', 'student')),
    version_line text NOT NULL CHECK (version_line IN ('baseline', 'v1_no_ureg', 'v2_full')),
    prn_step smallint CHECK (prn_step BETWEEN 0 AND 20),
    gnn_layer smallint NOT NULL CHECK (gnn_layer >= 1),
    is_online_enabled boolean NOT NULL DEFAULT false,
    is_default boolean NOT NULL DEFAULT false,
    emb_preserve_ratio double precision NOT NULL CHECK (emb_preserve_ratio > 0 AND emb_preserve_ratio <= 1),
    edge_preserve_ratio double precision NOT NULL CHECK (edge_preserve_ratio > 0 AND edge_preserve_ratio <= 1),
    disk_fp16_mb double precision,
    disk_fp32_mb double precision,
    rss_working_mb double precision,
    mobile_item_sparse_mb double precision,
    gflops double precision,
    recall20 double precision,
    ndcg20 double precision,
    ego_p50_ms double precision,
    artifact_relpath text,
    metrics_json jsonb NOT NULL DEFAULT '{}'::jsonb,
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- 确保线上最多只有一个默认推荐模型
CREATE UNIQUE INDEX model_registry_single_default_idx ON lightgnn.model_registry (is_default)
WHERE
    is_default;

CREATE TABLE lightgnn.benchmark_logs (
    log_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source text NOT NULL CHECK (source IN ('server_realtime', 'server_offline', 'mobile_edge')),
    model_key text NOT NULL REFERENCES lightgnn.model_registry (model_key),
    device_name text NOT NULL DEFAULT 'local-dev',
    app_user_id bigint REFERENCES lightgnn.app_users (app_user_id) ON DELETE SET NULL,
    cold_load_ms double precision CHECK (cold_load_ms >= 0),
    inference_latency_ms double precision NOT NULL CHECK (inference_latency_ms >= 0),
    peak_rss_mb double precision CHECK (peak_rss_mb >= 0),
    top20_jaccard double precision CHECK (top20_jaccard BETWEEN 0.0 AND 1.0),
    payload jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX benchmark_logs_source_model_idx ON lightgnn.benchmark_logs (
    source,
    model_key,
    created_at DESC
);

CREATE TABLE lightgnn.recommendation_runs (
    run_id uuid PRIMARY KEY,
    app_user_id bigint NOT NULL REFERENCES lightgnn.app_users (app_user_id) ON DELETE CASCADE,
    persona_app_user_id bigint REFERENCES lightgnn.app_users (app_user_id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    snapshot jsonb NOT NULL,
    analysis jsonb NOT NULL
);

CREATE INDEX recommendation_runs_owner_time_idx ON lightgnn.recommendation_runs (
    app_user_id, persona_app_user_id, created_at DESC, run_id DESC
);

-- 后端登录账号可加入此角色；基础数据与预设 Persona 由管理账号写入。
ALTER TABLE lightgnn.app_users ENABLE ROW LEVEL SECURITY;

CREATE POLICY app_users_read ON lightgnn.app_users
    FOR SELECT TO lightgnn_app USING (true);

CREATE POLICY app_users_manage_non_personas ON lightgnn.app_users
    FOR ALL TO lightgnn_app
    USING (account_type IN ('registered', 'guest'))
    WITH CHECK (account_type IN ('registered', 'guest'));

REVOKE EXECUTE ON ALL ROUTINES IN SCHEMA lightgnn FROM PUBLIC;
GRANT USAGE ON SCHEMA lightgnn TO lightgnn_app;
GRANT SELECT ON lightgnn.movielens_users, lightgnn.movies, lightgnn.ratings,
    lightgnn.movie_stats, lightgnn.movie_metadata, lightgnn.movie_display,
    lightgnn.model_registry TO lightgnn_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON lightgnn.app_users, lightgnn.app_movie_views,
    lightgnn.app_movie_preferences TO lightgnn_app;
GRANT INSERT ON lightgnn.benchmark_logs TO lightgnn_app;
GRANT SELECT, INSERT ON lightgnn.recommendation_runs TO lightgnn_app;
GRANT SELECT (
    log_id, source, model_key, device_name, cold_load_ms,
    inference_latency_ms, peak_rss_mb, top20_jaccard, payload, created_at
) ON lightgnn.benchmark_logs TO lightgnn_app;
GRANT EXECUTE ON FUNCTION lightgnn.persona_movie_history(bigint, bigint) TO lightgnn_app;

COMMIT;
