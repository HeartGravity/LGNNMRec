# LightGNN 数据导入

在已激活所需 Python 环境的 Windows 命令提示符（`cmd.exe`）中进入 LightGNN 项目根目录。目标数据库需要已应用 `db/movielens_schema_v2.sql`，导入使用根目录 `.env` 中的 PostgreSQL 管理账号。可选的 `POSTGRES_HOST` 和 `POSTGRES_PORT` 默认是 `127.0.0.1` 和 `5432`。环境变量优先于 `.env`，每个命令也接受 `--env-file`。

```bat
python -m pip install -r db\requirements.txt
python -m db.import_all --check-only
python -m db.import_all
```

`--check-only` 验证本地原始文件哈希、NPZ 和 PKL 的模型交互及模型资产尺寸信息，无需访问 PostgreSQL。实际导入按下列顺序分阶段提交。每个阶段可单独重跑。全量 `COPY` 会在 PostgreSQL 数据盘使用临时表、索引及 WAL 空间，运行前确认 Docker 数据盘容量。

| 命令 | 默认输入 | 写入 |
| --- | --- | --- |
| `python -m db.import_raw` | `ori_data/ml-20m` 下的 `movies.csv`、`links.csv`、`ratings.csv` | `movies`、`movielens_users`、`ratings` |
| `python -m db.import_training` | 相邻项目 `LightGCN-PyTorch-master/data/ml-20m` 的 NPZ、映射、清单及 `Datasets/sparse_ml20m` 的三个 PKL | 模型索引、评分切分和 `movie_stats`。匹配原始 ID、评分和时间戳后写入切分。PKL 仅使用自己生成并信任的文件。 |
| `python -m db.import_models` | `outModels` 中已解包的 FP16 核心模型、中间教师和 `mobile` 资产 | `model_registry`。存储相对 `outModels` 的路径、实际字节数和 SHA-256。初次登记默认启用 PRN11 作为默认模型。历史 `tstMat` 选模指标单独保存为开发集结果。 |

## 扩展电影元数据

先导入电影基础目录。如已有提前生成的 `results.json`，可以离线导入。将下例中的路径替换为实际文件路径。默认将其中的 TMDB 结果按 `zh-CN` 保存。如报告使用英文请求，附加 `--results-language en-US`。

```bat
python -m db.import_metadata --results-json "D:\path\to\results.json"
```

在线补全从 `.env` 读取 `TMDB_READ_ACCESS_TOKEN` 或 `TMDB_API_KEY`，以及 `OMDB_API_KEY`。默认使用已配置的两个来源。可以先补 100 部高热度的模型内电影，再扩大到全目录。

```bat
python -m db.import_metadata --fetch --scope model --limit 100
python -m db.import_metadata --fetch --scope all
```

- TMDB 默认 **20 次请求/秒**，`--tmdb-rps` 上限 40。以 IMDb 查找备用 TMDB ID 时，会验证返回电影的 IMDb ID。中文缺标题或简介时补抓英文。
- OMDb 默认 **10 次请求/秒**，使用 Basic 账号的 **100,000 次/日**本地上限。`db/.cache/metadata_quota.sqlite3` 按 UTC 日和密钥指纹累计实际发起的请求，包括重试。可以用 `--omdb-daily-limit` 给同一密钥的其他工具留额度，远端拒绝或达到配额时会暂停该来源。
- 批次成功即提交，退出后可用同一命令续抓。成功记录跳过，临时失败下次重试，已落库的 `not_found` 或 `mismatch` 可加 `--retry-terminal` 重查。`--limit` 限制的是电影范围。同一次运行对重复的外部 ID 共用一次查询，与 `movie_display` 中的双源回退一致。
- 始终使用 MovieLens 原始标题、IMDb ID 和 TMDB ID 作为基础目录信息。导入程序只保存电影字段和海报链接。

