-- Optional demo presets backed by the canonical ML-20M model index mapping.
INSERT INTO lightgnn.app_users (
    account_type, bound_ml_user_id, display_name, persona_tag, persona_desc
)
SELECT 'dataset_persona', u.user_id, seed.display_name, 'MovieLens-20M', seed.description
FROM (VALUES
    (0, 'MovieLens 示例 A', '模型用户索引 0 的匿名观影档案'),
    (1, 'MovieLens 示例 B', '模型用户索引 1 的匿名观影档案'),
    (2, 'MovieLens 示例 C', '模型用户索引 2 的匿名观影档案')
) AS seed(user_idx, display_name, description)
JOIN lightgnn.movielens_users AS u USING (user_idx)
ON CONFLICT (bound_ml_user_id) DO NOTHING;
