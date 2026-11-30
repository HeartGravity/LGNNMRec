### 有关项目的资源

本项目使用的原始数据集movielens-20m可以从movielens官方网站处下载，另外实验使用的经过处理后的数据集以及训练后导出的模型资源可以从以下链接获取

- 原始数据集：https://files.grouplens.org/datasets/movielens/
- 处理后数据集：https://drive.google.com/drive/folders/1GebeGdgMdtcgzshNHrNKFgxVggMLMDjw?usp=sharing
- 导出模型（包含最终的教师、中间增强教师、剪枝后的学生模型）：https://drive.google.com/drive/folders/1XTfdk0suX2wpgnsohV2smGoAQrtt1oe6?usp=sharing

## Windows 后端开发

项目文档中的 Windows 命令统一使用命令提示符（`cmd.exe`）。

电影门户提供注册登录、访客会话、电影查询、浏览历史、Persona 交互和多模型 Top-N 推荐。后端还提供推荐对比、图解释和离线测评接口。启动命令和接口说明见 [FastAPI 后端](./backend/README.md)。

## Windows 前端开发

电影门户使用 Vue 3 和 Vite 接入本地 FastAPI。独立的算法实验室提供模型测评、在线推理分析与图解释。入口和双终端启动命令见 [前端 README](./frontend/README.md)。

## 🙏 致谢 (Acknowledgements)

本项目的工作基于并深受以下开源项目和学术论文的启发。特别感谢香港大学 (HKUDS) 研究团队开源的 [LightGNN](https://github.com/HKUDS/LightGNN) 代码库，为本项目提供了坚实的代码基础和理论指导。

- **开源代码库**: [HKUDS/LightGNN](https://github.com/HKUDS/LightGNN)
- **原论文作者**: Guoxuan Chen, Lianghao Xia, Chao Huang

如果本项目的代码或思路对您有所帮助，也请支持并引用原作者的工作。

### 📚 引用 (Citation)

如果你在学术研究或毕业设计中使用了本项目相关的代码或模型，请按照以下格式引用原始论文：

**BibTeX:**

```bibtex
@article{chen2025lightgnn,
  title={LightGNN: Simple Graph Neural Network for Recommendation},
  author={Chen, Guoxuan and Xia, Lianghao and Huang, Chao},
  journal={arXiv preprint arXiv:2501.03228},
  year={2025}
}
```
