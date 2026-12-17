# SemEval 2027 Task 11 · VAKRA-Advanced

本项目为 [SemEval 2027 Task 11](https://sites.google.com/view/vakrasemeval2027) 开发 Agent Harness，研究工具检索、任务规划和记忆机制能否提高复杂工具调用任务的成功率。实验在相同的 ST1–ST4 样本上比较不同模型和 Harness，用 IBM 官方 Evaluator 评测，同时记录调用次数、耗时和 Token 消耗。

| 要做的事 | 修改位置 |
| --- | --- |
| 换模型、选赛道和领域、调整样本数与并发 | [config.yaml](config.yaml) |
| 配置模型和 Judge 的地址、模型 ID、密钥 | 将 [.env.example](.env.example) 复制为本地 `.env` |
| 修改 Agent 或增加实验方法 | [harnesses/](harnesses/) 和 [注册入口](harnesses/__init__.py) |
| 调整部署、抽样、运行和评测流程 | [scripts/](scripts/) |

## 首次部署

需要 Linux CPU 主机、可用的 Docker Engine 和 Compose v2、Git、Make，以及 uv 或带 venv 的 Python 3。数据目录建议放在本地磁盘，部分共享文件系统不支持 SQLite 锁。

```bash
git clone --recurse-submodules https://github.com/krrrlww/semeval-2027-task11-vakra.git
cd semeval-2027-task11-vakra
make setup
cp .env.example .env
chmod 600 .env
```

`make setup` 用 uv 创建 Python 3.12 环境，下载[公开数据](https://huggingface.co/datasets/ibm-research/VAKRA)，构建并启动 IBM 的四个 Docker 服务，检查选中任务的 MCP 工具。重复执行会复用已有数据和镜像。切换数据版本、划分或 IBM 版本后重新执行。

在 `.env` 填写 `FLASH_*`，使用代理提供的实际模型 ID 和 HTTPS 地址。OpenAI 兼容接口用 `openai`，原生 Anthropic 接口用 `anthropic`。评测单独填写 `JUDGE_*`，默认使用 Groq，也可在配置中选 RITS。

## 运行实验

默认使用 `flash` 和 IBM LangGraph ReAct，从四个赛道的训练集各抽 1 题。

```bash
make check                    # 每个模型及 Judge 各一次短请求，可能计费
make run                      # 终端会打印 RUN=...，将该行复制到 shell 执行
make eval RUN="$RUN"          # 调用官方 Judge，可能多次计费
```

只检查环境用 `make check API=0`。推理中断或失败时，在评测前用 `make run RUN="$RUN"` 续跑。保持代码、配置和任务集合一致，成功项会跳过，旧的失败轨迹会保留。

在 `config.yaml` 中修改以下字段即可开始下一组实验，无需重建镜像。

- `models: [gpt, claude]` 使用两组同名前缀的凭据。所有组合共享一次抽样。
- `dataset.subtasks: [2, 4]` 选择赛道，`domains: {2: [airline]}` 只限制 ST2。每个赛道的抽样总数由 `samples_per_subtask` 指定，支持整数或分赛道设置。
- `runtime` 控制任务并发、迭代次数、单题模型调用上限和超时。评测并发单独设置，每个赛道内部按官方本地模式逐域评测。

## 查看结果

每次实验保存在独立的 `runs/<实验名>_<时间>/` 下。

| 文件 | 内容 |
| --- | --- |
| `config.yaml`、`tasks.json`、`versions.json` | 参数、任务 UUID、模型和代码及数据版本 |
| `summary.csv`、`summary.json` | 单题用量、错误和程序执行成功率。执行成功只代表 Agent 返回了结果 |
| `<模型>/<Harness>/stN/` | `trajectories/` 原始轨迹、`predictions/` 官方预测、`usage.json` 用量、`scores.json` 官方评分 |
| `scores_summary.json` | 按模型、Harness 和赛道汇总 IBM 指标及评测完整性 |

评测先用官方校验器检查预测格式，按 UUID 匹配本次样本，再调用 Evaluator。ST4 缺少官方 `policy_judge.py` 时标记为不完整，并返回非零退出码。拿到文件后，在首次评测前设置 `evaluation.policy_judge`。默认只下载公开训练数据，受限测试集需另行授权。

## 开发 Harness

[ReAct](harnesses/react/adapter.py) 直接复用 [IBM VAKRA](https://github.com/IBM/vakra) 的 Agent 工厂。新方法在 `harnesses/<名称>/` 实现官方 `AgentInterface` 并返回 `AgentResponse`，按 ReAct 的工厂签名注册，再改 `config.yaml` 的 `harnesses`。[CUGA](harnesses/cuga/) 和 [PenguinHarness](harnesses/penguin/) 暂未接入。

`vakra/` 固定为官方子模块。部署只在 `.state/` 的副本中调整 CPU 依赖，去掉示例客户端，用 IBM 脚本生成训练集 ST1 工具映射。Agent 通过 MCP 使用工具，容器不挂载参考答案。模型密钥、轨迹和数据均留在本机。
