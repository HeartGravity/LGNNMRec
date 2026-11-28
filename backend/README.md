# LightGNN 电影门户后端

FastAPI 服务使用 PostgreSQL 16 中的 MovieLens-20M 目录、扩展元数据和应用交互表。模型推理在 Windows 的 Python 3.12.7 Conda 环境中使用 NumPy 和 SciPy 在 CPU 上运行。

## 代码结构

| 目录或文件 | 职责 |
| --- | --- |
| `main.py` | 应用入口、启动预热、路由注册和异常响应 |
| `api/` | 账号、电影、历史、模型和推荐接口 |
| `core/` | 数据库连接池、会话鉴权和模型初始化 |
| `schemas/` | 按接口分组的请求校验和响应结构 |
| `repositories/` | 电影展示、模型登记和数据集索引的共享查询 |
| `inference/` | FP16 模型加载、稀疏传播、模型缓存和 Top-N 排序 |

## 在 Windows 启动

在 Windows 命令提示符（`cmd.exe`）中进入项目根目录。将下例中的 `<conda_name>` 换成实际的 Conda 环境名。已有数据的数据库只需应用会话迁移。新数据库先按 [建库与导入说明](../db/README.md) 完成阶段二。

```bat
set "LIGHTGNN_CONDA_ENV=<conda_name>"
conda run -n "%LIGHTGNN_CONDA_ENV%" python -m pip install -r backend\requirements.txt
docker compose up -d --wait postgres

docker compose exec -T postgres sh -c "PGUSER=$POSTGRES_USER PGDATABASE=$POSTGRES_DB exec psql -X -v ON_ERROR_STOP=1 -f -" < db\migrations\001_app_sessions.sql

conda run --no-capture-output -n "%LIGHTGNN_CONDA_ENV%" python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

迁移可以重复执行。服务从根目录 `.env` 读取现有 `POSTGRES_*` 配置，环境变量优先。服务连接使用 `lightgnn_app` 角色。如果使用独立的 PostgreSQL 登录账号，数据库管理员需授予该账号 `lightgnn_app` 角色。会话默认有效 24 小时，可通过 `LIGHTGNN_SESSION_HOURS` 配置。Vue 本地开发的默认跨域来源为 `http://localhost:5173` 和 `http://127.0.0.1:5173`，可用 `LIGHTGNN_CORS_ORIGINS` 覆盖。

需要联调 Persona 时，可执行以下脚本。它按现有模型索引 `0`、`1`、`2` 添加示例，已绑定的预设会保留。

```bat
docker compose exec -T postgres sh -c "PGUSER=$POSTGRES_USER PGDATABASE=$POSTGRES_DB exec psql -X -v ON_ERROR_STOP=1 -f -" < db\seed_demo_personas.sql
```

服务启动后，在 Swagger 中执行 `POST /api/v1/auth/guest` 或 `POST /api/v1/auth/register`，复制 `access_token`，点击 **Authorize** 并输入令牌即可测试当前访问者的接口。 [Swagger](http://127.0.0.1:8000/docs) · [健康检查](http://127.0.0.1:8000/health)

## 模型加载与推荐

服务按 `lightgnn.model_registry` 的登记记录从 `outModels` 加载 FP16 稀疏 NPZ，校验文件大小、SHA-256、模型参数和 MovieLens 索引维度。用 `LIGHTGNN_MODEL_DIR` 可指定其他模型根目录，登记的 `artifact_relpath` 仍相对于该目录。更新 MovieLens 索引映射后重启服务，以重新校验用户和电影的索引范围。

启动时预热已启用的默认模型。当前数据库的默认模型为 `v2_prn11`。请求中传入 `model_key` 可为该次请求切换模型。其他已启用模型在首次使用时加载，也可调用模型加载接口提前预热。服务默认缓存最近使用的两个模型，可用 `LIGHTGNN_MODEL_CACHE_SIZE` 配置为 1 到 6。模型登记和默认模型由数据库管理。

以下示例可直接在 CMD 中运行。

```bat
curl.exe "http://127.0.0.1:8000/api/v1/models"
curl.exe "http://127.0.0.1:8000/api/v1/recommendations/dataset?user_idx=0&top_k=20"
curl.exe -X POST "http://127.0.0.1:8000/api/v1/models/00_teacher_l6/load"
curl.exe "http://127.0.0.1:8000/api/v1/recommendations/dataset?user_idx=0&top_k=20&model_key=00_teacher_l6"
```

推荐列表带有排名、得分和电影卡片。`top_k` 默认为 20，范围是 1 到 100。模型推荐的分数为向量内积，同一请求的条目按分数从高到低排列。`inference_ms` 是本次计算向量和排序的耗时，模型文件加载与全图传播耗时由模型接口单独返回。

- **MovieLens 用户与 Persona**使用已传播的用户表示，并过滤 `ratings.model_split = 'train'` 中的电影。Persona 另按实际访问者过滤当前 Persona 上登记过反馈的电影，应用反馈由现有偏好表保存。
- **应用账号与访客**优先返回符合所选题材的训练热度榜。收到带 `item_idx` 的喜欢或至少 4 分的评分后，依据对应电影在剪枝图或教师图各层的表示，以等权邻居聚合构造新用户向量。隐藏和不喜欢会排除该电影作为正反馈种子。聚合得到全零向量时回退到热度榜。推荐候选过滤已经评分、喜欢、不喜欢、标为已看或隐藏的电影。

模型被禁用时，显式选择或加载返回 `409`。默认模型或已登记的模型资产不可用时，相关推理请求返回 `503`，可在服务日志查看校验结果。

## 接口

业务接口统一使用 `/api/v1` 前缀。

| 请求 | 用途 |
| --- | --- |
| `POST /auth/register` | 使用 `email`、`display_name`、`password` 注册并签发会话 |
| `POST /auth/login` | 使用 `email`、`password` 登录 |
| `POST /auth/guest` | 创建访客并签发会话，可选 `display_name` |
| `POST /auth/logout` | 注销当前令牌 |
| `GET /me` · `PUT /me/onboarding` | 查询访问者和当前 Persona · 保存 `preferred_genres` |
| `GET /personas` · `PUT /me/context` | 列出预设 · 根据 `persona_app_user_id` 切换会话上下文，传 `null` 回到本人 |
| `GET /movies` · `GET /movies/genres` · `GET /movies/{movie_id}` | 电影分页、搜索、题材列表和详情 |
| `POST /movies/{movie_id}/views` · `GET /me/history/views` | 记录一次浏览并查询当前上下文的浏览事件，可选 `dwell_seconds` |
| `GET` / `PUT /me/movies/{movie_id}/preference` | 查询或整组替换应用评分、喜欢、不喜欢、已看、隐藏状态 |
| `GET /me/history/interactions` | 查询当前上下文中的评分与观影交互 |
| `GET /dataset/users/ratings` | 按匿名 MovieLens `user_id` 或 `user_idx` 查询原始评分，可按 `split` 筛选 |
| `GET /models` · `GET /models/{model_key}` | 查询模型登记、在线状态及加载状态 |
| `POST /models/{model_key}/load` | 加载并预热指定的在线模型 |
| `GET /recommendations/dataset` | 按 MovieLens `user_id` 或 `user_idx` 获取推荐，二者选一 |
| `GET /me/recommendations` | 为当前账号、访客或已切换的 Persona 获取推荐 |

- 电影搜索参数 `q` 匹配展示标题、原语标题和 MovieLens 标题，支持与 `genre`、`year`、`model_only` 一起使用。`sort` 支持 `popular`、`newest`、`title` 和 `movie_id`。默认热度取自训练数据预聚合。
- 分页参数为 `page` 和 `page_size`，默认 `1` 和 `20`，每页最多 `100` 条。响应包含 `items`、`page`、`page_size` 和 `total`。电影详情和交互路径使用原始 `movie_id`，`item_idx` 是供模型使用的下标，可能为空。
- 应用交互从 `Authorization: Bearer <access_token>` 识别访问者。电影详情查询与浏览事件独立，前端可用一次 `POST` 明确记录一次访问。同一个 Persona 的浏览和偏好按实际访问者隔离。每个登录会话分别保存其当前 Persona。
- 偏好写入字段为 `rating`、`is_favorite`、`is_disliked`、`watched`、`is_hidden`。评分为 `0.5` 到 `5.0`，步长 `0.5`。`PUT` 参数中省略的字段恢复默认值，传 `{}` 可清除整条应用覆写。Persona 历史使用数据库的合并函数，清除覆写后恢复原始评分。
- 匿名 MovieLens 历史中的 `split` 支持 `train`、`valid`、`test` 和 `unassigned`。返回字段 `model_split` 为 `null` 时，表示该评分未分配到模型切分。
