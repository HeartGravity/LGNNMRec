# LightGNN 电影门户后端

FastAPI 服务使用 PostgreSQL 16 中的 MovieLens-20M 目录、扩展元数据和应用交互表。模型推理在 Windows 的 Python 3.12.7 Conda 环境中使用 NumPy 和 SciPy 在 CPU 上运行。

## 代码结构

| 目录或文件 | 职责 |
| --- | --- |
| `main.py` | 应用入口、启动预热、路由注册和异常响应 |
| `api/` | 账号、电影、历史、模型、推荐和测评接口 |
| `core/` | 数据库连接池、会话鉴权和模型初始化 |
| `schemas/` | 按接口分组的请求校验和响应结构 |
| `repositories/` | 电影展示、模型登记、数据集索引和测评日志查询 |
| `inference/` | FP16 模型加载、稀疏传播、模型缓存、Top-N 排序和图检查 |
| `evaluation/` | 评测数据集、排名指标、Windows CPU 基准和离线测评命令 |

## 在 Windows 启动

在 Windows 命令提示符（`cmd.exe`）中进入项目根目录。将下例中的 `<conda_name>` 换成实际的 Conda 环境名。已有数据的数据库可应用以下迁移。新数据库先按 [建库与导入说明](../db/README.md) 完成阶段二。

```bat
set "LIGHTGNN_CONDA_ENV=<conda_name>"
conda run -n "%LIGHTGNN_CONDA_ENV%" python -m pip install -r backend\requirements.txt
docker compose up -d --wait postgres redis

docker compose exec -T postgres sh -c "PGUSER=$POSTGRES_USER PGDATABASE=$POSTGRES_DB exec psql -X -v ON_ERROR_STOP=1 -f -" < db\migrations\001_app_sessions.sql
docker compose exec -T postgres sh -c "PGUSER=$POSTGRES_USER PGDATABASE=$POSTGRES_DB exec psql -X -v ON_ERROR_STOP=1 -f -" < db\migrations\002_benchmark_read.sql
docker compose exec -T postgres sh -c "PGUSER=$POSTGRES_USER PGDATABASE=$POSTGRES_DB exec psql -X -v ON_ERROR_STOP=1 -f -" < db\migrations\003_recommendation_runs.sql

conda run --no-capture-output -n "%LIGHTGNN_CONDA_ENV%" python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

迁移可以重复执行。服务从根目录 `.env` 读取现有 `POSTGRES_*` 配置，环境变量优先。服务连接使用 `lightgnn_app` 角色。如果使用独立的 PostgreSQL 登录账号，数据库管理员需授予该账号 `lightgnn_app` 角色。会话默认有效 24 小时，可通过 `LIGHTGNN_SESSION_HOURS` 配置。Vue 本地开发的默认跨域来源为 `http://localhost:5173` 和 `http://127.0.0.1:5173`，可用 `LIGHTGNN_CORS_ORIGINS` 覆盖。

需要联调 Persona 时，可执行以下脚本。它按现有模型索引 `0`、`1`、`2` 添加示例，已绑定的预设会保留。

```bat
docker compose exec -T postgres sh -c "PGUSER=$POSTGRES_USER PGDATABASE=$POSTGRES_DB exec psql -X -v ON_ERROR_STOP=1 -f -" < db\seed_demo_personas.sql
```

服务启动后，在 Swagger 中执行 `POST /api/v1/auth/guest` 或 `POST /api/v1/auth/register`，复制 `access_token`，点击 **Authorize** 并输入令牌即可测试当前访问者的接口。 [Swagger](http://127.0.0.1:8000/docs) · [健康检查](http://127.0.0.1:8000/health)

## Redis 目录缓存

API 默认连接 `redis://127.0.0.1:6379/0`。可用 `LIGHTGNN_REDIS_URL` 指定其他地址，设为空值可关闭。Redis 暂不可用时，API 自动回查 PostgreSQL。

| 缓存内容 | 有效时间 |
| --- | --- |
| 公开电影库前 10 页的浏览与筛选 | 90 秒 |
| 首页热门影片、每日推荐的公共候选和匹配数 | 3 分钟 |
| 影片详情 | 5 分钟 |
| 题材列表 | 15 分钟 |

用户的交互数、评分、浏览足迹、会话和个性推荐结果实时读取数据库或推理。自由文本搜索也直接查询 PostgreSQL。更新目录数据后，缓存按上述时间自然过期。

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

## 结果展示与测评

`/evaluation/compare` 为同一个 MovieLens 用户返回多个模型的 Top-N 电影卡片、逐条命中、题材计数、Recall/NDCG@20/40 和列表 Jaccard。默认对比教师与当前启用的默认模型，可重复传入 `model_key` 选择 1 到 4 个在线模型。每个模型返回准备耗时、是否已驻留和实际排名耗时。Recall 和 NDCG 固定在 20 和 40 截断。Jaccard 使用本次展示的 Top-N 列表。多题材电影分别计入各题材，缺少对应切分标签的用户返回空值指标。

`/evaluation/explanation` 读取模型实际导出的 FP16 图权重和初始嵌入。图数据展示用户近期训练电影与其双向权重，任意方向的权重非零即标为保留。嵌入数据包含该用户及前几部推荐电影的原始维度值和非零项数，可用于绘制热力图。

`/evaluation/models` 提供模型包体、CSR 中保留的嵌入项和边数、理论 SpMM FLOPs 和测评结果。聚合指标来自同一次报告，默认优先选择该切分下最近的全量运行。用 `/evaluation/runs` 获取运行 ID 后，可用 `run_id` 选择指定报告。模型资产或数据集指纹更新后，旧报告的测评指标会显示为空值。

```bat
curl.exe "http://127.0.0.1:8000/api/v1/evaluation/models"
curl.exe "http://127.0.0.1:8000/api/v1/evaluation/runs?split=valid"
curl.exe "http://127.0.0.1:8000/api/v1/evaluation/compare?user_idx=0&top_k=20&model_key=00_teacher_l6&model_key=v2_prn11"
curl.exe "http://127.0.0.1:8000/api/v1/evaluation/explanation?user_idx=0&model_key=v2_prn11"
```

### 离线测评

在启动步骤中设置环境名后，从项目根目录执行。第一条对两个模型做固定随机抽样，可用于检查资产和评测流程。第二条对指定的六个模型做全量留出评测，并在所有模型完成后将同一批结果写入现有的 `lightgnn.benchmark_logs`。省略 `--models` 时测评所有在线启用的模型。

```bat
conda run --no-capture-output -n "%LIGHTGNN_CONDA_ENV%" python -m backend.evaluation.run --split valid --models 00_teacher_l6 v2_prn11 --sample-users 256 --dry-run
conda run --no-capture-output -n "%LIGHTGNN_CONDA_ENV%" python -m backend.evaluation.run --split valid --models 00_teacher_l6 01_mid_teacher_l4 v2_prn05 v2_prn10 v2_prn11 v2_prn12
```

- PostgreSQL 的 `valid` 对应 `valMat.pkl`，用于锁定权重后的回顾性留出评测。`test` 对应训练时的 `tstMat.pkl`，用于查看选模口径的结果。模型登记里已有的 `checkpoint_selection_at_20` 也使用 `tstMat.pkl`。
- 所有模型使用同一批有目标交互的 MovieLens 用户，过滤各自训练集中已交互电影，从完整模型目录排名。按用户计算 Recall 和 NDCG 后取均值。精确同分使用 `item_idx` 升序打破平局。离线精度使用批量 FP32 内积，交互对比使用单用户在线打分。
- 报告记录 FP16 文件 SHA-256、数据集与用户评测输入指纹、覆盖范围、设备和运行参数。`ranking` 为预热后单用户 Top-20 的纯计算 P50/P95。冷启动耗时包括文件校验解包和全图传播，峰值 RSS 在独立模型进程启动预热后读取。内存和包体以 MiB 计。

## 接口

业务接口统一使用 `/api/v1` 前缀。

| 请求 | 用途 |
| --- | --- |
| `POST /auth/register` | 使用 `email`、`display_name`、`password` 注册并签发会话 |
| `POST /auth/login` | 使用 `email`、`password` 登录 |
| `POST /auth/guest` | 创建访客并签发会话，可选 `display_name` |
| `POST /auth/logout` | 注销当前令牌 |
| `GET /me` · `PUT /me/onboarding` | 查询访问者和当前 Persona · 在同一事务保存 `preferred_genres`、可选的 `favorite_movie_ids` 及完成状态 |
| `GET /me/profile/taste` | 需 Bearer。获取当前上下文的口味卡、分布、主创、活动时间线和高停留未评分影片 |
| `GET /personas` · `PUT /me/context` | 列出预设及其基准评分概览 · 根据 `persona_app_user_id` 切换会话上下文，传 `null` 回到本人 |
| `GET /movies` · `GET /movies/genres` · `GET /movies/{movie_id}` | 电影组合筛选与排序、分页、题材列表和详情 |
| `GET /movies/{movie_id}/similar` | 通过最终物品嵌入查找相似电影，目录外影片使用题材与热度 |
| `GET /movies/trending` | 按 MovieLens 评分人数降序、电影 ID 升序返回前 10 部，支持 `limit=20` |
| `POST /movies/{movie_id}/views` · `GET /me/history/views` | 记录一次浏览并查询当前上下文的浏览事件，可选 `dwell_seconds` |
| `GET` / `PUT /me/movies/{movie_id}/preference` | 查询应用偏好和 Persona 基准评分，或整组替换应用反馈状态 |
| `GET /me/history/interactions` | 查询当前上下文中的评分与观影交互 |
| `GET /me/history/timeline` | 按当前会话和 Persona 分页合并可见反馈与浏览。支持 `all`、`favorites`、`negative`、`views`、`hidden` |
| `PUT /movies/{movie_id}/views/{view_id}` | 将自己的浏览记录更新为累计前台停留秒数，重试与乱序请求保留较大值 |
| `GET /dataset/users/ratings` | 按匿名 MovieLens `user_id` 或 `user_idx` 查询原始评分，可按 `split` 筛选 |
| `GET /models` · `GET /models/{model_key}` | 查询模型登记、在线状态及加载状态 |
| `POST /models/{model_key}/load` | 加载并预热指定的在线模型 |
| `GET /recommendations/dataset` | 按 MovieLens `user_id` 或 `user_idx` 获取推荐，二者选一 |
| `GET /me/recommendations` | 为当前账号、访客或已切换的 Persona 获取推荐。Persona 可用 `include_test_hits=true` 标注当前 Top 20 的 `tstMat.pkl` 命中 |
| `GET /me/recommendations/tuning` | 读取模型目录的精确匹配数量、当前身份的去重互动影片数。传入 `batch` 时返回一批定锚电影 |
| `POST /me/recommendations` | 生成当次片单，保存交互快照、候选顺序和执行分析，返回 `run_id` |
| `GET /me/recommendation-runs` | 分页获取当前账号和 Persona 的推荐记录 |
| `GET /me/recommendation-runs/{run_id}` | 回看当次模型、阶段耗时、推理图证据和 Top-20 片单 |
| `POST /me/recommendation-runs/{run_id}/compare` | 接收 `model_key`，复用原记录的交互与偏好快照运行另一模型 |
| `GET /evaluation/models` · `GET /evaluation/runs` | 测评看板数据和离线运行记录 |
| `GET /evaluation/benchmarks` | 按来源、模型、设备与协议分页读取云端和端侧实测记录 |
| `GET /evaluation/curves` | 读取训练阶段两条剪枝曲线和教师基线，附数据库中的实时在线标记 |
| `GET /evaluation/compare` | 查看同一用户的模型排名、命中和推荐重合度 |
| `GET /evaluation/explanation` | 查看训练交互的图权重及初始嵌入，支持 `history_offset` 分页和 `include_embeddings=false` 仅取边 |

- 电影搜索参数 `q` 匹配展示标题、原语标题和 MovieLens 标题，可叠加 `genre`、`year`、`model_only` 和下述筛选。`sort` 默认为 `popular`，使用训练数据的预聚合热度。原有 `newest`、`title` 和 `movie_id` 排序继续可用。
- 分页参数为 `page` 和 `page_size`，默认 `1` 和 `20`，每页最多 `100` 条。响应包含 `items`、`page`、`page_size` 和 `total`。电影详情和交互路径使用原始 `movie_id`，`item_idx` 是供模型使用的下标，可能为空。
- 应用交互从 `Authorization: Bearer <access_token>` 识别访问者。电影详情查询与浏览事件独立，前端可用一次 `POST` 明确记录一次访问。同一个 Persona 的浏览和偏好按实际访问者隔离。每个登录会话分别保存其当前 Persona。
- 偏好写入字段为 `rating`、`is_favorite`、`is_disliked`、`watched`、`is_hidden`。评分为 `0.5` 到 `5.0`，步长 `0.5`。`PUT` 参数中省略的字段恢复默认值，传 `{}` 可清除整条应用覆写。Persona 历史使用数据库的合并函数，清除覆写后恢复原始评分。
- 匿名 MovieLens 历史中的 `split` 支持 `train`、`valid`、`test` 和 `unassigned`。返回字段 `model_split` 为 `null` 时，表示该评分未分配到模型切分。

### 口味画像

`top_people` 和 `top_unrated` 默认均为 8，范围均为 1–20。前者分别限制导演榜和演员榜。响应的 `context` 与 `GET /me` 相同，`is_cold_start` 表示当前上下文没有可见反馈或浏览。此时各榜单为空，次数和画像维度为零，缺少依据的均分与跨度为 `null`。

- Persona 评分取合并历史，访问者本人的上下文取显式偏好。浏览按访问者和当前 Persona 同时隔离。隐藏电影从整份画像中排除。同一部电影在画像中只计一次，每次可见浏览都计入浏览次数。
- `overview.interaction_count` 为当前可见的历史或偏好记录数加浏览次数。`avg_rating` 只使用已评分影片。`rating_delta` 为用户均分减去全部 MovieLens 原始评分的均值。每个服务进程首次处理非空画像时从只读 `ratings` 计算一次全库均值并缓存，重新导入基准数据后重启进程。星级采用 0.5 分档。时间跨度同时覆盖反馈和浏览，上映年份跨度使用已知年份。
- `genre_preferences` 每个题材分别计影片数、均分、喜欢数和不喜欢数。年代和片长分布只计已知值。片长桶为 `<=90`、`91-120`、`121-150`、`>150`。导演和演员按接触过的影片数降序、姓名升序；每人附最多三部代表作，优先喜欢、评分高的电影，再按电影 ID 排序。
- `activity_timeline` 按 UTC 自然月统计每部影片最后一条有效历史记录及逐次浏览。`unrated_high_dwell` 只展示累计正停留、未评分且未标记不喜欢的可见影片，按总秒数降序，同值按电影 ID。
- `mainstream_index` 是 MovieLens 评分人数至少 1,000 人的影片占比，`niche_index` 是少于 100 人的影片占比。两项都以已探索影片总数为分母。`strictness_index` 为 `(5 − 用户均分) / 4.5`，`genre_diversity` 为 `1 − Σ(题材次数占比²)`，`vintage_index` 是已知年份中 2000 年以前影片的占比。缺少对应样本的维度为零。经典、严选、多题材、热门四类徽章依次以 0.6、0.6、0.75、0.6 为阈值，首个命中项作为称号。

### 电影筛选与相似推荐

`year_min/year_max` 和 `min_runtime/max_runtime` 均为包含端点的范围。年份为 1870–2100，片长单位为分钟。精确 `year` 可与范围组合，矛盾或倒置区间返回 422。`min_rating` 按 MovieLens 五分制筛选。`has_poster` 包括主海报和备用海报，`has_backdrop` 检查背景图路径；两者均支持 true、false 和省略。`director` 对单个导演姓名做忽略大小写的字面子串匹配。列表总数使用与条目相同的筛选条件。

| 新排序 | 入选条件 | 主排序键 |
| --- | --- | --- |
| `rating` | 至少 50 人评分 | MovieLens 均分、评分人数降序 |
| `hidden_gems` | MovieLens 均分至少 3.85，评分人数 100–3000 | MovieLens 均分、TMDB 评分、评分人数降序 |
| `runtime_asc` | 全部匹配影片 | 片长升序，热度降序 |

空片长和空 TMDB 评分排在同组末尾，最终按 `movie_id` 稳定分页。电影摘要卡片同时提供 `backdrop_path`、`runtime_minutes`、`ml_avg_rating`、`ml_rating_count`、`tmdb_rating`、`directors` 和 `alternate_poster_url`。

相似推荐的 `top_k` 默认 12，范围 1–30。已索引影片默认使用已启用的默认模型，也可用 `model_key` 指定。响应中 `source=model` 时，`similarity_score` 为最终物品嵌入的余弦值，排除自身和零向量，平分按 `item_idx` 升序。目标为零向量时返回空列表。`inference_ms` 仅计相似度计算与排序。无索引影片返回 `source=genre_fallback`，分数为题材集合 Jaccard，相同分数按训练热度、电影 ID 排序；`model_key` 和 `inference_ms` 均为 `null`。显式指定的模型仍会校验登记及在线状态。未知影片或显式模型返回 404，显式禁用模型返回 409，模型推理所需资产不可用返回 503。

### 剪枝曲线

`version_line` 取 `all`（默认）、`v1_no_ureg` 或 `v2_full_lightgnn`。服务先读取 `LIGHTGNN_CURVES_PATH` 指定的 JSON，默认使用模型根目录下的 `pareto_curve_data.json`。相对配置路径从项目根目录解析，修改配置后重启后端。文件格式对应仓库 `export_curves.py` 的 `build_pareto_json`。

- 文件有效时返回 `source=pareto_json`。默认导出文件缺失时，合并仓库的训练汇总 CSV 和登记表实际指标，返回 `source=training_csv`。显式指定的导出文件缺失或训练汇总不可用时可回退到登记点 `source=registry_fallback`。已存在的文件损坏或不可读时返回 503。
- `dataset=ml-20m`，`metric_split` 与测评接口共用切分描述，训练选模指标对应 `tstMat.pkl`。`baselines` 固定提供 `teacher`、`mid_teacher` 两个键，缺少基线时值为 `null`。`series` 按所选版本返回数组，按 PRN 升序排列。登记值 `v2_full` 映射为 `v2_full_lightgnn`。
- 两种来源共用 `model_key`、`prn_step`、`recall20`、`ndcg20` 与包体字段。实际及目标保留率均为 0–1，`*_mib` 为 MiB，`recall_vs_*_pct` 为相对基线百分比（100 表示持平）。缺测值返回 `null`。在线标记始终从数据库按模型键关联，未登记的导出点为 `false`。

### 在 Windows CMD 验证

先启动后端，用已有访问者令牌替换 `YOUR_ACCESS_TOKEN`。下面示例中的电影 1 和 226 分别覆盖本机 MovieLens-20M 的有索引和无索引情况。

```bat
set "API=http://127.0.0.1:8000/api/v1"
set "TOKEN=YOUR_ACCESS_TOKEN"
curl.exe -H "Authorization: Bearer %TOKEN%" "%API%/me/profile/taste?top_people=3&top_unrated=5"
curl.exe "%API%/movies?year_min=1990&year_max=2005&min_runtime=90&max_runtime=150&has_poster=true&sort=hidden_gems&page_size=5"
curl.exe -i "%API%/movies?min_runtime=140&max_runtime=90"
curl.exe "%API%/evaluation/curves?version_line=v2_full_lightgnn"
curl.exe "%API%/movies/1/similar?top_k=3"
curl.exe "%API%/movies/226/similar?top_k=3"
```

从项目根目录可运行离线单元测试。开启集成测试还需要已导入的 MovieLens-20M、示例 Persona、本机模型和 FastAPI TestClient 的 HTTP 客户端依赖（当前 `cook` 环境已具备）。集成测试走应用连接池与真实鉴权，访客、会话、反馈和浏览写入在同一测试事务内回滚。

```bat
conda run -n cook python -B -m unittest discover -s backend/tests -p test_incremental.py -v
set "LIGHTGNN_INTEGRATION_TESTS=1"
conda run -n cook python -B -m unittest discover -s backend/tests -v
set "LIGHTGNN_INTEGRATION_TESTS="
```

## 阶段三与原计划对照

下表记录 2026 年 11 月 29 日的核对结果。当时 OpenAPI 有 27 个操作，包含健康检查。后续新增的 v1/v2 剪枝曲线、口味画像和相似电影接口见上表。

| 原计划要求 | 核对结果 |
| --- | --- |
| Top-N 推荐、用户切换、海报与命中 | 已覆盖。支持按任意有索引的 MovieLens 用户取推荐，通过 Persona 体验预设历史，也支持新用户的题材热度和正反馈冷启动。模型对比接口按 `valid` 或 `test` 提供逐条命中与题材计数。 |
| 多模型热加载及同屏对比 | 核心能力已覆盖。六个实际资产已登记并完成留出评测，五个可在线使用。中间教师仅用于离线测评，实际登记的是 PRN05、PRN10、PRN11、PRN12。模型按请求切换，支持预热、列表 Jaccard 和纯打分耗时。 |
| 反馈写入与实时重算 | 部分覆盖。喜欢、评分、已看、隐藏等反馈可写入数据库。新用户再次请求推荐时按已有逐层表示聚合，Persona 则按反馈过滤既有推荐。实时局部 2-hop 教师/学生重算、全图 HTTP 压测和指标推送仍待实现。 |
| 边剪枝与嵌入解释 | 训练图解释已覆盖。接口返回近期训练交互的双向导出权重、MovieLens 评分和题材，以及用户和推荐电影的初始嵌入。原始评分中未入训练图的电影需另作历史或去噪对照。 |
| 基准查询、压缩曲线与端侧上报 | 服务端基准已覆盖。六个模型的 `valMat` 留出测评覆盖 129,787 名有留出交互的用户，看板提供包体、保留参数、理论 FLOPs、CPU 峰值 RSS、耗时和 Recall/NDCG@20/40。`tstMat` 选模指标单列。v1/v2 全剪枝曲线的接口、移动端上报与云端对照仍待接入。 |
| 缓存与本机延迟目标 | 模型使用进程内缓存，Redis 缓存公开目录、详情与每日推荐候选。40 次单路预热 PRN11 Top-20 请求实测 HTTP P50 13.51 ms、P95 19.26 ms。多模型对比已实测通过，长时间并发和 OOM 验收在集成阶段验证。 |

阶段三额外提供了邮箱注册登录、访客会话、题材画像、显式浏览记录、按访问者隔离的 Persona 反馈、模型预热接口和离线运行历史。这些接口用于门户联调和测评复核。
