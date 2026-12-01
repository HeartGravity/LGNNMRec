# LGNNMRec 电影门户

LGNNMRec（Light GNN Movie Recommendation）使用 Vue 3、TypeScript、Vite、Tailwind CSS 和 Element Plus。电影门户提供首页、电影库、电影详情、账号、Persona、历史和个性化推荐。独立的算法实验室使用 ECharts 5 与 AntV G6 展示模型测评和在线推理过程。

## 在 Windows CMD 启动

先在一个 CMD 窗口启动现有后端。对于已经完成初始化的数据库，可以直接运行下面的命令。首次配置数据库时按 [后端启动说明](../backend/README.md) 应用相应的 SQL 脚本。

```bat
cd /d D:\SE_Master\LightGNN
docker compose up -d --wait postgres
conda run --no-capture-output -n cook python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

另开一个 CMD 窗口启动前端。需要 Node.js 20.19+ 或 22.12+。

```bat
cd /d D:\SE_Master\LightGNN\frontend
npm ci
npm run dev
```

打开 [电影门户](http://127.0.0.1:5173) 或 [算法实验室](http://127.0.0.1:5173/lab.html)。Vite 将同源的 `/api` 请求转发到 `127.0.0.1:8000`。后端端口变更时，可在运行 Vite 前用 `set "VITE_API_TARGET=http://127.0.0.1:8001"` 指定地址。浏览器只在当前标签页保存可恢复的会话令牌。

## 首页和电影库

首页中央可以直接搜索片名或登录账号。登录后同一位置可进入个人推荐。顶部“浏览电影库”打开 [电影库](http://127.0.0.1:5173/movies)，可按题材、年份和模型目录筛选、排序和翻页。旧版首页搜索和筛选链接自动跳转到电影库。

首页通过 `GET /api/v1/movies/trending` 从 MovieLens 评分人数前 100 部电影中随机取得最多 18 部有海报的影片。整组用于海报墙，抽取顺序的前 10 部按评分人数降序排列在 Trending 中。卡片序号表示本组名次，星标为 MovieLens 五分制平均分。点击海报进入详情，返回首页可继续浏览同一组影片，刷新首页会重新抽取。

## 算法实验室

- **模型测评**读取已有模型登记和测评报告。可切换 `valMat` 留出与 `tstMat` 选模、变更运行报告和 Top-20/40，查看精度、包体与召回散点、保留率、资源耗时和完整指标表。选模切分缺少离线报告时，页面展示训练阶段记录的 Top-20 精度。
- **在线推理**支持按 MovieLens 原始用户 ID 或模型索引分析，默认对照 PRN11 和 Teacher，也可选择单模型。依次展示训练电影过滤、模型驻留或预热、打分与排序和模型解释，结果包含命中、Jaccard 与题材分布。流程卡片使用页面请求耗时，模型文件准备、全图传播和纯打分耗时使用后端接口各自返回的数据。
- **图与嵌入解释**读取所选主模型的最近 30 条训练交互和 5 个推荐电影的初始嵌入。可筛选保留和剪除边、查看双向权重，并在热力图中查看每一维的 FP16 导出值。流程页面展示后端已提供的阶段，模型热加载后从已有传播结果完成在线排序。

## 构建

```bat
npm run build
npm run preview
```

构建产物在 `dist`，包含 `index.html` 和 `lab.html`。本机预览可分别打开 [电影门户](http://127.0.0.1:4173) 与 [算法实验室](http://127.0.0.1:4173/lab.html)。使用独立的静态服务器时，优先返回已有静态文件，将电影门户的客户端路由回退到 `index.html`，并把同源的 `/api` 转发给 FastAPI。
