
##  LightGNN的模型训练部分

本项目的模型训练部分的思路来自LightGNN的论文和原始仓库，原论文和项目资源如下：

- 论文：[[2501.03228\] LightGNN: Simple Graph Neural Network for Recommendation](https://arxiv.org/abs/2501.03228)
- 论文源代码：[HKUDS/LightGNN: [WSDM'25\] "LightGNN: Simple Graph Neural Network for Recommendation"](https://github.com/HKUDS/LightGNN)

模型的训练在一张NVIDIA RTX 4090 24GB上完成，实验环境为`Python 3.12(Ubuntu 22.04)+PyTorch 2.5.1+CUDA 12.4`，预计数据和模型（包括导出模型）占用空间在30GB左右。

项目和原论文使用的原始模型都是LightGCN模型，由于训练针对的数据集不同，在原作者的代码仓库上进行了调整修改，具体修改或者新增的代码见下表：

| 代码文件             | 代码操作类型 | 具体操作                                                     |
| -------------------- | ------------ | :----------------------------------------------------------- |
| `DataHandler.py`     | 改动         | 新增`ml-100k`/`ml-20m`数据集路径；适配PyTorch 2.x稀疏张量，教师图转为CSR格式；增强图在CPU分块计算且缓存为`.npz`防OOM；负采样改写为批量向量化实现。 |
| `Main.py`            | 改动         | TF32和BF16混合精度训练与梯度裁剪，改用GPU张量切片训练并将全图传播移出 batch 循环；新增预热保护、动态学习率与轮次控制；Stage 3仅保存学生模型以压缩`.mod`体积。 |
| `Model.py`           | 改动         | COO计算改用SpMM以防显存膨胀；引入节点子采样与`logsumexp`防止OOM及数值上溢；损失计算复用缓存嵌入、L2正则针对当前batch活跃节点，中间教师阶段关闭自对比正则。 |
| `Params.py`          | 改动         | 训练参数部分新增剪枝预热轮数`prune_warmup_epoch`和分剪枝轮次动态学习率`use_dynamic_lr`、`lr_list`，调整部分原有的参数默认值适配ml-20m的数据集规模 |
| `pretrainTeacher.py` | 改动         | 将`trainEpoch`改为基于NumPy随机排列与GPU张量切片的批处理方式，消除DataLoader瓶颈；在`testEpoch`中加入`torch.no_grad()`并将全图卷积移出batch循环。 |
| `pruning_gcn.py`     | 改动         | 新增在CPU上通过`(row, col)`键编码与二分查找对齐中间教师边权，替代易OOM的GPU稀疏乘；重构`get_mask_distribution`，复用缓存嵌入并按 50 万边分块计算内积、与CSR边序严格一致。 |
| `Utils/Utils.py`     | 改动         | 在`infoNCE`中加入4096负样本子采样与`logsumexp`，防止显存与数值溢出；将KL散度改写为BPR损失`binary_cross_entropy_with_logits`提升混合精度下的数值稳定性。 |
| `convert_ml20m.py`   | 新增         | 将预处理后的MovieLens-20M`.npz`数据转换为训练所需的`.pkl`文件（COO矩阵），内置SHA-256校验、坐标一致性检查、零数据泄漏与非零度数验证，并支持与原始`ratings.csv`的时序交叉核验。 |
| `parse_his.py`       | 新增         | 兼容CPU/GPU安全反序列化含CUDA Tensor的`.his`文件，按PRN轮次切分累积训练记录并可结合日志补全末轮精确峰值，支持打印对比表、逐Epoch明细、导出CSV及绘制稀疏度-精度曲线图。 |
| `export_sparse.py`   | 新增         | 轻量化导出脚本，支持探测`.mod`结构、对齐基础图/增强图CSR拓扑并物理剔除零边与零嵌入条目，打包导出紧凑CSR格式（FP32/FP16）及 `meta.json`，支持端侧物品表导出与重载Top-20一致性校验。 |
| `batch_export.sh`    | 新增         | Shell批量导出脚本，一键调用`export_sparse.py`导出Stage 1教师、Stage 2中间教师及Stage 3代表性剪枝档位（PRN 06/10/11/12）的FP32/FP16与端侧权重并执行校验。 |
| `export_curves.py`   | 新增         | 批量导出基线模型与全套PRN 1–12检查点，整合`meta.json`与离线指标CSV生成前端ECharts直读的 `pareto_curve_data.json`，并通过软链接挂载线上核心模型。 |
| `benchmark.py`       | 新增         | 多维度轻量化基准测试脚本：评测导出模型的磁盘体积、冷启动加载耗时、理论GFLOPs、CPU/GPU全图传播延迟与峰值显存、单用户Top-20 打分延迟、L-hop局部子图增量传播耗时及抽样精度复核。 |
| `verify_online.py`   | 新增         | 线上核心模型精准复核脚本：通过独立子进程隔离测量真实冷启动CPU RSS内存增量（稀疏存储态与解包工作态），并在GPU上对100%全量测试集复核Recall@20与NDCG@20。 |

整个训练过程按照原论文的结构可以分为三个阶段，分别为初始教师模型的训练、中间增强教师模型的训练、剪枝学生模型的训练。

在训练过程中使用到的参数说明如下：

### 通用参数

| 参数名                         | 参数类型     | 参数说明                          | 默认值      |
| ------------------------------ | ------------ | --------------------------------- | ----------- |
| `--dataset`                    | `str`        | 指定训练的数据集                  | gowalla     |
| `--gpu`                        | `str`        | 指定运行的GPU编号                 | 2           |
| `--seed`                       | `int`        | 全局随机种子                      | 1234        |
| `--latdim`                     | `int`        | 用户和物品的初始嵌入维度$d$       | 64          |
| `--gnn_layer`                  | `int`        | 图卷积传播层数$L$                 | 6->4->2     |
| `--batch`                      | `int`        | 训练批次大小                      | 4096        |
| `--tstBat`                     | `int`        | 测试批次大小                      | 64          |
| `--lr`                         | `float`      | Adam优化器学习率                  | 1e-3        |
| `--reg`                        | `float`      | 嵌入参数的L2权重衰减系数          | 1e-7        |
| `--tstEpoch`                   | `int`        | 测试集评测间隔（单位Epoch）       | 1           |
| `--topk`                       | `int`        | 测评指标Recall和NDCG的截断        | 20          |
| `--model_save_path`            | `str`        | 最优模型权重文件保存路径前缀      | ./outModels |
| `--his_save_path`              | `str`        | 训练历史指标文件保存路径前缀      | ./History   |
| `--mask_epoch`                 | `int`        | 带可学习边权的训练轮数            | 600         |
| `--use_ereg/ereg`              | `bool/float` | 是否对可学习边权施加L2正则及系数  | True/1e-8   |
| `--distill_from_teacher_model` | `bool`       | 阶段二从初始教师蒸馏的开关        | False       |
| `--distill_from_middle_model`  | `bool`       | 阶段三从中间增强模型蒸馏的开关    | False       |
| `--use_emb_level_kd`           | `bool`       | 是否使用嵌入层对比蒸馏InfoNCE     | True        |
| `--cdreg/tempcd`               | `float`      | InfoNCE的损失权重和温度系数       | 1e-2/0.1    |
| `--use_pre_level_kd`           | `bool`       | 是否使用预测层软目标蒸馏KL散度    | True        |
| `--softreg/tempsoft`           | `float`      | KL散度的损失权重和温度系数        | 1.0/0.03    |
| `--topRange`                   | `int`        | 预测层蒸馏随机采样的user-item数量 | 100000      |
| `--train_2nd_best_gap`         | `float`      | 次优edge模型允许低于最优的比例    | 0.99        |

### 阶段一：初始教师模型的训练使用的参数

| 参数名             | 参数类型 | 参数说明                       | 默认值 |
| ------------------ | -------- | ------------------------------ | ------ |
| `--epoch_tea`      | `int`    | 教师模型训练总轮数             | 600    |
| `--load_model_tea` | `str`    | 断点续训加载的教师模型路径前缀 | None   |
| `--load_his_tea`   | `str`    | 断点续训加载的训练记录前缀     | None   |
| `--adj_aug`        | `bool`   | 是否构建/加载高阶加强图        | True   |

第一阶段的训练主要是对初始的教师模型的训练，base模型使用的是LIghtGCN模型，代码入口为`pretrainTeacher.py`，这里的`--adj_aug`参数是和后面阶段二三有关的参数，由于该参数的默认值为`True`，而在第一阶段教师模型的训练中不需要使用增强的高阶图增强训练，所以训练命令中需要显式的包含`--adj_aug=False`，考虑到使用数据集的规模，综合考量了训练速度和模型表现，训练时使用的参数组合如下，命令需要在训练的根目录下运行。可以在此基础上继续探索调优：

```bash
nohup python -u pretrainTeacher.py \
    --gpu 0 \
    --dataset ml-20m \
    --adj_aug False \
    --epoch_tea 400 \
    --tstEpoch 10 \
    --batch 16384 \
    --tstBat 1024 \
    --lr 0.0005 \
    --reg 1e-8 \
    --latdim 128 \
    --gnn_layer 6 \
    --topk 20 \
    --model_save_path ./outModels/ml20m/teacher/tea_dim128_ly6_lr5e-4_reg1e-8 \
    --his_save_path ./outModels/ml20m/teacher/tea_dim128_ly6_lr5e-4_reg1e-8 \
    > ./logs/teacher_ml20m_ly6_lr5e-4_reg1e-8.log 2>&1 &
```

该命令会将训练的过程情况输入到log文件中，方便训练结束之后查看，如果想在训练过程中实时查看可以直接使用python命令启动训练，或者选择输入日志的方式并使用下面的命令查看：

```bash
tail -f ./logs/teacher_ml20m_ly6_lr5e-4_reg1e-8.log
```

对于训练得到的his文件，可以直接简单使用python命令查看，结果会以测评轮次、训练损失、Recall@20、NDCG@20显示。

```bash
python -c "
import pickle
m = pickle.load(open('./outModels/ml20m/teacher/tea_dim128_ly6_lr5e-4_reg1e-8.his', 'rb'))
for idx, (r, n, l) in enumerate(zip(m['TestRecall'], m['TestNDCG'], m['TrainLoss'])):
    print(f'Eval #{idx}: TrainLoss={l:.4f} | TestRecall={r:.4f} | TestNDCG={n:.4f}')
"
```

### 阶段二：中间增强教师模型训练专用参数

| 参数名                 | 参数类型 | 参数说明                           | 默认值 |
| ---------------------- | -------- | ---------------------------------- | ------ |
| `--train_middle_model` | `bool`   | 是否开启中间教师模型的训练         | False  |
| `--teacher_model`      | `str`    | 加载的阶段一训练的教师模型路径     | None   |
| `-adj_aug`             | `bool`   | 是否构造/加载高阶增强图            | True   |
| `--adj_aug_layer`      | `int`    | 高阶图增强的跳数，设置为1时表示2跳 | 1      |

阶段二中对阶段一的教师模型进行蒸馏，同时引入了增强图的信息，在原有教师模型使用的训练数据基础上引入了更多的信息，这里相比原仓库删掉了有关增强边的抽样参数，在`DataHandler.py`中统一采用了每个节点Top-100的分块截断。示例的训练命令如下，可以在此基础上进行调整：

```bash
nohup python -u Main.py \
    --gpu=0 \
    --dataset='ml-20m' \
    --mask_epoch=150 \
    --batch=16384 \
    --tstEpoch=5 \
    --lr=2e-4 \
    --reg=1e-8 \
    --ereg=1e-9 \
    --latdim=128 \
    --gnn_layer=4 \
    --adj_aug=True \
    --adj_aug_layer=1 \
    --cdreg=1e-2 \
    --softreg=1.0 \
    --tempsoft=0.03 \
    --teacher_model=./outModels/ml20m/teacher/tea_dim128_ly6_lr5e-4_reg1e-8.mod \
    --model_save_path=./outModels/ml20m/stage2_ereg1e-9/mid_tea_ckpts \
    --his_save_path=./outModels/ml20m/stage2_ereg1e-9/mid_tea_his \
    --distill_from_teacher_model=True \
    --train_middle_model=True > ./logs/ml20m/stage2_mid_tea_ereg1e-9.log 2>&1 &
```

### 阶段三：剪枝学生模型训练专用参数

| 参数名                         | 参数类型 | 参数说明                               | 默认值 |
| ------------------------------ | -------- | -------------------------------------- | ------ |
| `--middle_teacher_model`       | `str`    | 阶段二训练的中间增强教师模型文件路径   | None   |
| `--train_stu_from_break_point` | `bool`   | 是否从指定剪枝断点续训学生模型         | False  |
| `--break_point`                | `str`    | 指定的断点续训的学生模型文件路径       | None   |
| `--PRUNING_START`              | `int`    | 迭代剪枝的起始PRN轮次（从0开始）       | 1      |
| `--PRUNING_END`                | `int`    | 迭代剪枝的结束PRN轮次                  | 13     |
| `--pruning_percent_adj`        | `float`  | 单轮迭代中交互图边的剪枝比例           | 0.05   |
| `--pruning_percent_emb`        | `float`  | 单轮迭代中embedding的剪枝比例          | 0.2    |
| `--prune_warmup_epoch`（新增） | `int`    | 更新最优指标并触发剪枝掩码的最小epoch  | 8      |
| `esc_train_prn_run`            | `int`    | 跳过指定PRN轮次的训练                  | -1     |
| `--use_dynamic_epoch`（新增）  | `bool`   | 是否按照PRN轮次动态调整epoch           | False  |
| `--lr_list`（新增）            | `list`   | 各轮次学习率，默认[0, 80, ..., 140]    | 见说明 |
| `--keep_adj_weights2next_prn`  | `bool`   | 是否将本轮学习的边权延续到下一剪枝轮次 | False  |
| `--use_adj_random_pruning`     | `bool`   | 是否用随机丢弃代替可学习边剪枝（消融） | False  |
| `--use_emb_random_pruning`     | `bool`   | 是否用随机丢弃代替可学习embedding剪枝  | False  |
| `--use_mTea2drop_edges`        | `bool`   | 边剪枝决策时是否使用中间教师的emb预测  | True   |
| `--use_tea2drop_edges`         | `bool`   | 边剪枝决策时是否使用原始教师的emb预测  | False  |
| `--use_adj_mask_aug`           | `bool`   | 是否启用重要度蒸馏                     | False  |
| `--adj_mask_aug1`              | `float`  | 重要度蒸馏的系数                       | 5e-2   |
| `--use_SM_edgeW2aug`           | `bool`   | 是否使用中间教师学到的对齐边权项       | False  |
| `--adj_mask_aug2`              | `float`  | 对齐边权项的系数                       | 1      |
| `--use_dynamic_adj_mask_aug1`  | `bool`   | 是否分剪枝轮次动态调整重要度蒸馏系数   | False  |
| `--adj_mask_aug_list1`         | `list`   | 权重列表（默认[5e-2,...]）             | 见说明 |
| `--use_dynamic_adj_mask_aug2`  | `bool`   | 是否分剪枝轮次动态调整对齐边权项系数   | False  |
| `--adj_mask_aug_list2`         | `list`   | 权重列表（默认[1,...]）                | 见说明 |
| `--use_subspecreg`             | `bool`   | 是否使用子空间子对比均匀性正则         | True   |
| `--subspcreg`                  | `float`  | 损失权重                               | 1e-4   |
| `--use_dynamic_subspcreg`      | `bool`   | 是否分剪枝轮次动态调整子对比均匀正则   | False  |
| `--subspcreg_list`             | `list`   | 权重列表（默认[1e-4,...]）             | 见说明 |
| `--hyper_contr_start_prn_run`  | `int`    | 启用子空间子对比均匀性正则的起始PRN    | 2      |
| `--hyper_contr_end_prn_run`    | `int`    | 启用子空间子对比均匀性正则的结束PRN    | 13     |
| `--use_contr_deno`             | `bool`   | 是否使用均匀性约束辅助分母项           | True   |

在阶段三的训练中发现每个PRN轮次中适配的训练轮次和学习率以轮次的前后有所区别，如果几个PRN都使用相同的`lr`、`epoch`和`hyper_contr_loosen_factor`，得到的各个PRN的测试结果如下图。

![](https://raw.githubusercontent.com/HeartGravity/PictureHub/main/imgs/20261129231753508.png)

明显看到在PRN 5后的两个评价指标迅速下降，并且查看his文件发现从PRN 2后的剪枝模型训练过程中最佳的epoch出现的位置都比较靠前，推测是后面剪枝轮次的训练中由于热启动继承了上一轮学习到的嵌入，但是使用了和前面剪枝轮次相同的`lr`，导致了后面的轮次出现了一致的过拟合现象，于是针对不同的剪枝轮次动态调整超参数组合，同时开启论文的抗过平滑模块`use_subspcreg`重新训练，得到的结果有所改善。

![](https://raw.githubusercontent.com/HeartGravity/PictureHub/main/imgs/20261129232618149.png)

有效延缓了PRN轮次后期的指标的持续下降，但是这一部分没有进行更进一步的细致调参，达到的效果差强人意。

阶段三的训练示例命令如下：

```bash
nohup python -u Main.py \
    --gpu=0 \
    --dataset='ml-20m' \
    --use_dynamic_epoch=True \
    --use_dynamic_lr=True \
    --prune_warmup_epoch=8 \
    --esc_train_prn_run=1 \
    --batch=16384 \
    --tstEpoch=4 \
    --reg=1e-8 \
    --ereg=1e-9 \
    --latdim=128 \
    --gnn_layer=2 \
    --adj_aug=True \
    --adj_aug_layer=1 \
    --cdreg=1e-2 \
    --softreg=1.0 \
    --tempsoft=0.03 \
    --use_adj_mask_aug=True \
    --use_SM_edgeW2aug=True \
    --adj_mask_aug1=0.1 \
    --adj_mask_aug2=1.5 \
    --use_mTea2drop_edges=True \
    --use_tea2drop_edges=False \
    --use_contr_deno=False \
    --use_subspcreg=True \
    --subspcreg=1e-4 \
    --hyper_contr_start_prn_run=4 \
    --hyper_contr_end_prn_run=12 \
    --pruning_percent_adj=0.15 \
    --pruning_percent_emb=0.20 \
    --PRUNING_START=1 \
    --PRUNING_END=12 \
    --train_stu_from_break_point=True \
    --break_point=./outModels/ml20m/stage3_student_agg/fnl_stu_ckpts_best_global_100_100.mod \
    --middle_teacher_model=./outModels/ml20m/stage2_ereg1e-9/mid_tea_ckpts_best_global_100_100.mod \
    --model_save_path=./outModels/ml20m/stage3_student_agg_v2/fnl_stu_ckpts \
    --his_save_path=./outModels/ml20m/stage3_student_agg_v2/fnl_stu_his \
    --distill_from_middle_model=True \
    --distill_from_teacher_model=False \
    --train_middle_model=False > ./logs/ml20m/stage3_student_agg_v2.log 2>&1 &
```

训练后可以使用`parse_his.py`文件对训练得到的`.his`文件进行汇总并画出上面的对比折线图。

```bash
python parse_his.py \
    --his_dir ./outModels/ml20m/stage3_student_agg_v2 \
    --log ./logs/ml20m/stage3_student_agg_v2.log \
    --epoch_list 0,80,80,80,80,80,100,100,100,120,120,130,140 \
    --esc_train_prn_run 1 \
    --tst_epoch 4 \
    --csv ./stage3_agg_v2_summary.csv \
    --plot ./stage3_agg_v2_curve.png
```

其中`--csv`和`--plot`分别为指定的输出csv文件和折线图的路径。同时可以针对所有的训练过程模型以及输出的csv文件导出用作系统展示的曲线文件，使用根目录下的`batch_export_curves.py`完成操作

```bash
python batch_export_curves.py \
  --trn-mat ./Datasets/sparse_ml20m/trnMat.pkl \
  --mid-adj ./Datasets/sparse_ml20m/closure_adj_l1_topk100.npz \
  --teacher-ckpt ./outModels/ml20m/stage1_teacher/tea_dim128_ly6_lr5e-4_reg1e-8.mod \
  --mid-ckpt ./outModels/ml20m/stage2_midtea/ereg1e-9/mid_tea_ckpts_best_global_100_100.mod \
  --v1-dir ./outModels/ml20m/stage3_student/v1 \
  --v2-dir ./outModels/ml20m/stage3_student/v2 \
  --v1-csv ./stage3_agg_summary.csv \
  --v2-csv ./stage3_agg_v2_summary.csv \
  --out-root ./exported_models_curve \
  --online-root ./exported_models_online \
  --dtype both \
  --skip-existing
```

最后对于所有的模型可以进行一次快速的评估，主要针对其占用磁盘体积、冷加载速度、FLOPs、CPU/GPU全图耗时等表现进行评估，其中对于最终选出的针对线上部署的模型可以进行更深的压测，具体的各个操作如下：

```bash
# 全套 26 个模型：快速采集磁盘体积、冷加载、FLOPs、CPU/GPU 全图耗时（给前端的 ECharts 曲线用）
python benchmark_sparse.py \
  --exported-root ./exported_models_curve \
  --dtype fp16 \
  --skip-ego \
  --out-json ./exported_models_curve/benchmark_curve_report.json

# 线上精选 7 个核心模型：完整深度压测（含 L-hop 局部子图耗时 + tstMat.pkl Recall@20/NDCG@20 精度复核）
python benchmark_sparse.py \
  --exported-root ./exported_models_online \
  --dtype fp16 \
  --trn-mat ./Datasets/sparse_ml20m/trnMat.pkl \
  --tst-mat ./Datasets/sparse_ml20m/tstMat.pkl \
  --eval-users 2000 \
  --out-json ./exported_models_online/benchmark_online_report.json
```



