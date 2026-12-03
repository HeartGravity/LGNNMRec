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

首页的全屏倾斜海报墙固定取材于高热度影片，支持暂停和系统减少动态效果设置。点击放大镜可展开中英文片名联想和动态 Logo，返回箭头可收起搜索。下滚时，热门榜先全屏展示剧照，再缩进轮播，开始播放 MovieLens 评分人数前 10 部影片。卡片下方显示题材和一句简介，简介优先使用中文。登录或选择 Persona 后可进入「每日推荐」并切换在线推荐模型。

门户内的电影卡片会打开详情抽屉，关闭后回到原位置。详情也可从 `/movies/{movie_id}` 独立打开，支持半星评分、收藏、已看、隐藏或恢复，以及基于模型或题材的相似电影。顶部“电影库”提供现有的题材、年份和模型目录筛选，旧版首页搜索和筛选链接仍可跳转。

## 观影档案

观影档案展示当前账号、访客或 Persona 的口味报告，包括题材、年代、片长、活跃月份、常看主创和累计停留至少 30 秒的未评分影片。下方足迹可筛选喜爱、负反馈、浏览和 Persona 隐藏基准。恢复显示保留已有反馈，清除覆写恢复至数据集基准。

Persona 可查看所用 LightGNN 模型保留和剪除的训练边示例，并直接打开按页浏览的交互子图。档案的剪枝摘要使用公开的 MovieLens 训练基准。

## 每日推荐

零交互的新身份默认打开三步向导，也可以跳过观看精选。有交互的身份直接看片单，可按需展开「今日观影调音台」。题材、年代、片长、冷门探索度和定锚影片用于本次重排，页面显示真实候选数、模型排序与重排耗时。选中的条件可以单项撤回。标记不感兴趣后，第 21 名候补实时补位。Persona 科研对照在当前 Top 20 标注 `tstMat.pkl` 的实际测试命中。

## 算法实验室

- **压缩曲线**展示 v1 与 v2 的训练选模记录，支持切换压缩维度、Recall/NDCG 和检查点，可展开原有模型测评。
- **在线 A/B**为同一用户同屏显示最多四个模型的 Top-20/40、准备与排序耗时、逐条命中、两两 Jaccard 及题材分布。
- **图与嵌入**可由 Persona 档案或在线 A/B 直接打开，分页显示训练边并绘制用户及候选电影的 128 维初始嵌入。
- **云端与端侧**按模型、来源、设备和协议筛选 `benchmark_logs`，展示原始实测记录与缺测状态。

## 构建

```bat
npm run build
npm run preview
```

构建产物在 `dist`，包含 `index.html` 和 `lab.html`。本机预览可分别打开 [电影门户](http://127.0.0.1:4173) 与 [算法实验室](http://127.0.0.1:4173/lab.html)。使用独立的静态服务器时，优先返回已有静态文件，将电影门户的客户端路由回退到 `index.html`，并把同源的 `/api` 转发给 FastAPI。
