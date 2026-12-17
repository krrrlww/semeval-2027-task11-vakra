# SemEval 2027 Task 11 · VAKRA-Advanced

本项目用于开发和评测参加 [SemEval 2027 Task 11](https://sites.google.com/view/vakrasemeval2027) 的工具调用 Agent。目标是提高 Agent 在企业数据查询、API 选择、多步推理和多源信息整合任务中的成功率，同时控制模型调用成本。

团队基于 IBM VAKRA 开发 Agent 的执行逻辑（Harness），在相同任务上对比不同模型和 Harness，并通过官方 Evaluator 评估改动的效果。

**当前范围**：团队的 Docker 批量运行入口支持 ST2 的 `beer_factory` 领域。ST1–ST4 的完整环境按 [IBM 官方部署流程](docs/official.md)搭建。

## 改配置

日常实验主要改 [`configs/batch.json`](configs/batch.json)，保存后直接运行，无需重建镜像。

| 要改什么 | 配置字段 | 用法 |
|---|---|---|
| 接入模型 | `models` | 为模型起一个别名。用 `id` 指定模型 ID，或用 `id_env` 从环境变量读取 |
| 切换 API 服务 | `base_url_env`、`key_env` | 在对应模型下填写环境变量名。地址和密钥在运行环境中设置，见[接口配置](docs/batch.md#配置模型接口) |
| 选择参与对比的模型 | `select` | 填写一个或多个模型别名，如 `["flash", "other"]` |
| 选择 Harness | `harnesses` | `react` 使用 IBM 的 LangGraph ReAct，`direct` 按模型返回的顺序直接调用工具 |
| 调整任务和并发 | `limit`、`seed`、`workers` | 分别控制抽样数量、随机种子和并发数 |

## 改代码

| 开发任务 | 从哪里开始 |
|---|---|
| 新增 Harness | 在 [`infra/harnesses.py`](infra/harnesses.py) 参考 `DirectTools` 实现 `AgentInterface`，在 `install()` 注册，再更新 [`scripts/batch.py`](scripts/batch.py) 的 Harness 允许列表 |
| 修改模型请求、参数或调用上限 | [`infra/gateway.py`](infra/gateway.py) 的 `forward()`、`Handler` 和 `REQUEST_LIMIT` |
| 修改抽样、并发调度或汇总 | [`scripts/batch.py`](scripts/batch.py) 的 `choose()`、`dispatch()` 和 `summarize()` |
| 修改单任务执行流程 | [`scripts/experiment.py`](scripts/experiment.py) 的 `execute()` 启动容器，[`infra/agent.py`](infra/agent.py) 的 `main()` 调用 IBM Runner |
| 扩展数据域 | 先看[数据清单](configs/st2.json)和 [`prepare()`](scripts/experiment.py)，再更新[工具路由](infra/service.py)、[镜像](infra/Dockerfile)、[数据库挂载](compose.yaml)及输入输出文件名 |
| 修改预测与参考答案的配对逻辑 | [`scripts/pair.py`](scripts/pair.py) 按 UUID 配对，评分交给[官方 Evaluator](docs/official.md#评测) |

`vakra/` 是固定版本的 IBM Git 子模块。团队适配代码放在 `scripts/` 和 `infra/`，上游升级见[贡献指南](CONTRIBUTING.md)。

## 本地开发

Linux 需要 Git、Make、Python 3.11+、Docker Engine 和 Compose v2。

```bash
git clone --recurse-submodules https://github.com/krrrlww/semeval-2027-task11-vakra.git
cd semeval-2027-task11-vakra
make build     # 首次运行或修改镜像内代码后执行
make plan      # 查看任务、模型和 Harness 组合
make batch     # 默认使用模拟模型，不调用付费 API
```

临时覆盖默认配置可用 `make batch ARGS="--models flash --harnesses react --limit 5"`。配置好接口后，加 `--live` 才会调用真实模型。结果写入 `runs/batch-*/`。

[批量运行与续跑](docs/batch.md) · [容器隔离与排障](docs/experiments.md) · [官方部署与评测](docs/official.md) · [协作规范](CONTRIBUTING.md)
