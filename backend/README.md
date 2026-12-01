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

在 Windows 命令提示符（`cmd.exe`）中进入项目根目录。将下例中的 `<conda_name>` 换成实际的 Conda 环境名。已有数据的数据库可直接应用会话和测评日志权限脚本。新数据库先按 [建库与导入说明](../db/README.md) 完成阶段二。

```bat
set "LIGHTGNN_CONDA_ENV=<conda_name>"
conda run -n "%LIGHTGNN_CONDA_ENV%" python -m pip install -r backend\requirements.txt
docker compose up -d --wait postgres

docker compose exec -T postgres sh -c "PGUSER=$POSTGRES_USER PGDATABASE=$POSTGRES_DB exec psql -X -v ON_ERROR_STOP=1 -f -" < db\migrations\001_app_sessions.sql
docker compose exec -T postgres sh -c "PGUSER=$POSTGRES_USER PGDATABASE=$POSTGRES_DB exec psql -X -v ON_ERROR_STOP=1 -f -" < db\migrations\002_benchmark_read.sql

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

## 结果展示与测评

`/evaluation/compare` 为同一个 MovieLens 用户返回多个模型的 Top-N 电影卡片、逐条命中、题材计数、Recall/NDCG@20/40 和列表 Jaccard。默认对比教师与当前启用的默认模型，可重复传入 `model_key` 选择 2 到 4 个在线模型。Recall 和 NDCG 固定在 20 和 40 截断。Jaccard 使用本次展示的 Top-N 列表。多题材电影分别计入各题材，缺少对应切分标签的用户返回空值指标。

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
| `GET /me` · `PUT /me/onboarding` | 查询访问者和当前 Persona · 保存 `preferred_genres` |
| `GET /personas` · `PUT /me/context` | 列出预设 · 根据 `persona_app_user_id` 切换会话上下文，传 `null` 回到本人 |
| `GET /movies` · `GET /movies/genres` · `GET /movies/{movie_id}` | 电影分页、搜索、题材列表和详情 |
| `GET /movies/trending` | 按 MovieLens 评分人数选取前 100 部电影，从其中有海报的影片随机返回最多 18 部，供门户首页展示 |
| `POST /movies/{movie_id}/views` · `GET /me/history/views` | 记录一次浏览并查询当前上下文的浏览事件，可选 `dwell_seconds` |
| `GET` / `PUT /me/movies/{movie_id}/preference` | 查询或整组替换应用评分、喜欢、不喜欢、已看、隐藏状态 |
| `GET /me/history/interactions` | 查询当前上下文中的评分与观影交互 |
| `GET /dataset/users/ratings` | 按匿名 MovieLens `user_id` 或 `user_idx` 查询原始评分，可按 `split` 筛选 |
| `GET /models` · `GET /models/{model_key}` | 查询模型登记、在线状态及加载状态 |
| `POST /models/{model_key}/load` | 加载并预热指定的在线模型 |
| `GET /recommendations/dataset` | 按 MovieLens `user_id` 或 `user_idx` 获取推荐，二者选一 |
| `GET /me/recommendations` | 为当前账号、访客或已切换的 Persona 获取推荐 |
| `GET /evaluation/models` · `GET /evaluation/runs` | 测评看板数据和离线运行记录 |
| `GET /evaluation/compare` | 查看同一用户的模型排名、命中和推荐重合度 |
| `GET /evaluation/explanation` | 查看训练交互的图权重及用户和电影的初始嵌入 |

- 电影搜索参数 `q` 匹配展示标题、原语标题和 MovieLens 标题，支持与 `genre`、`year`、`model_only` 一起使用。`sort` 支持 `popular`、`newest`、`title` 和 `movie_id`。默认热度取自训练数据预聚合。
- 分页参数为 `page` 和 `page_size`，默认 `1` 和 `20`，每页最多 `100` 条。响应包含 `items`、`page`、`page_size` 和 `total`。电影详情和交互路径使用原始 `movie_id`，`item_idx` 是供模型使用的下标，可能为空。
- 应用交互从 `Authorization: Bearer <access_token>` 识别访问者。电影详情查询与浏览事件独立，前端可用一次 `POST` 明确记录一次访问。同一个 Persona 的浏览和偏好按实际访问者隔离。每个登录会话分别保存其当前 Persona。
- 偏好写入字段为 `rating`、`is_favorite`、`is_disliked`、`watched`、`is_hidden`。评分为 `0.5` 到 `5.0`，步长 `0.5`。`PUT` 参数中省略的字段恢复默认值，传 `{}` 可清除整条应用覆写。Persona 历史使用数据库的合并函数，清除覆写后恢复原始评分。
- 匿名 MovieLens 历史中的 `split` 支持 `train`、`valid`、`test` 和 `unassigned`。返回字段 `model_split` 为 `null` 时，表示该评分未分配到模型切分。

## 阶段三与原计划对照

核对日期为 2026 年 11 月 29 日。当前 OpenAPI 有 27 个操作，包含健康检查。下表以已实现的接口和本机数据库中的实际资产、测评报告为依据。

| 原计划要求 | 核对结果 |
| --- | --- |
| Top-N 推荐、用户切换、海报与命中 | 已覆盖。支持按任意有索引的 MovieLens 用户取推荐，通过 Persona 体验预设历史，也支持新用户的题材热度和正反馈冷启动。模型对比接口按 `valid` 或 `test` 提供逐条命中与题材计数。 |
| 多模型热加载及同屏对比 | 核心能力已覆盖。六个实际资产已登记并完成留出评测，五个可在线使用。中间教师仅用于离线测评，实际登记的是 PRN05、PRN10、PRN11、PRN12。模型按请求切换，支持预热、列表 Jaccard 和纯打分耗时。 |
| 反馈写入与实时重算 | 部分覆盖。喜欢、评分、已看、隐藏等反馈可写入数据库。新用户再次请求推荐时按已有逐层表示聚合，Persona 则按反馈过滤既有推荐。实时局部 2-hop 教师/学生重算、全图 HTTP 压测和指标推送仍待实现。 |
| 边剪枝与嵌入解释 | 训练图解释已覆盖。接口返回近期训练交互的双向导出权重、MovieLens 评分和题材，以及用户和推荐电影的初始嵌入。原始评分中未入训练图的电影需另作历史或去噪对照。 |
| 基准查询、压缩曲线与端侧上报 | 服务端基准已覆盖。六个模型的 `valMat` 留出测评覆盖 129,787 名有留出交互的用户，看板提供包体、保留参数、理论 FLOPs、CPU 峰值 RSS、耗时和 Recall/NDCG@20/40。`tstMat` 选模指标单列。v1/v2 全剪枝曲线的接口、移动端上报与云端对照仍待接入。 |
| 缓存与本机延迟目标 | 当前使用进程内模型缓存。Redis 已在 Compose 定义，推荐和元数据缓存尚未接入。40 次单路预热 PRN11 Top-20 请求实测 HTTP P50 13.51 ms、P95 19.26 ms。多模型对比已实测通过，长时间并发和 OOM 验收在集成阶段验证。 |

阶段三额外提供了邮箱注册登录、访客会话、题材画像、显式浏览记录、按访问者隔离的 Persona 反馈、模型预热接口和离线运行历史。这些接口用于门户联调和测评复核。
