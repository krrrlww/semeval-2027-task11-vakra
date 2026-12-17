# SemEval 2027 · Task 11 — VAKRA-Advanced

[![Linux verification](https://github.com/krrrlww/semeval-2027-task11-vakra/actions/workflows/check.yml/badge.svg)](https://github.com/krrrlww/semeval-2027-task11-vakra/actions/workflows/check.yml)

团队实验仓库。用 IBM VAKRA 的 LangGraph ReAct、MCP 和评测器研究企业工具调用。当前优先建立可复现的 CPU 基线，首个回归用例选取 ST2 公开训练集中的一条 `beer_factory` 查询。

[赛题官网](https://sites.google.com/view/vakrasemeval2027) · [IBM 源码](https://github.com/IBM/vakra/tree/0e42cfd095692ea95248c8bd7afab963a0ba865b) · [官方部署](docs/official.md) · [实验与排障](docs/experiments.md) · [贡献指南](CONTRIBUTING.md)

## 选择运行方式

| 目标 | 入口 | 运行范围 |
|---|---|---|
| 部署 IBM 完整环境 | [官方流程](docs/official.md) | ST1–ST4。官方 Runner 在宿主机，工具环境在 Docker 中。需单独下载完整支持数据 |
| 检查代码、容器和接口 | `make verify` | ST2 单样本。官方 ReAct 与真实 SQLite 查询，模型响应由测试服务模拟，零付费调用 |
| 验证真实模型 | `make live` | 同一条公开任务，需 OpenAI 兼容的 Chat Completions 和工具调用接口，会计费 |
| 对预测结果评分 | [官方 Evaluator](docs/official.md#评测) | 单独准备参考轨迹和 Judge。执行成功、格式正确和评测通过分别记录 |

## Linux 快速开始

准备 Git、GNU Make、Python 3.11+、可用的 Docker Engine 和支持 `--wait` 与环境变量 secrets 的 Compose v2 或更新版。首次构建要访问 GitHub、Hugging Face、Docker Hub 和 PyPI。无需 GPU 或 API Key。

```bash
git clone --recurse-submodules https://github.com/krrrlww/semeval-2027-task11-vakra.git
cd semeval-2027-task11-vakra
make verify
```

已有工作副本可先运行 `make init`。分步排查用 `make doctor`、`make test`、`make data`、`make build`、`make smoke`。看到 `Execution and schema checks passed` 后查看 `runs/st2-smoke-*/manifest.json`。模拟服务按预设调用工具并回显查询结果，不能用于比较模型能力。

### 切换到真实 API

在已经通过验证的 Linux 环境用 Bash 执行。将地址和模型 ID 换成供应商实际提供的值，URL 保留版本前缀，省略 `/chat/completions`。

```bash
(
  export VAKRA_BASE_URL='https://your-provider.example/v1'
  export VAKRA_MODEL='your-model-id'
  read -rsp 'Provider key: ' DEEPSEEK_API_KEY && echo
  export DEEPSEEK_API_KEY
  make live
)
```

一次只提交一个 UUID。网关最多转发 5 次请求，每次最多 2,048 个输出 token。输入还包括工具定义和历史对话，实际费用取决于模型及缓存。CI 不配置模型密钥。

## ST2 验证路径

```mermaid
flowchart LR
    H[宿主机调度] -->|单条问题 · stdin| A[Agent 容器<br/>IBM Runner + ReAct + MCP]
    A -->|领域 REST| T[工具容器]
    T -->|只读| D[(单领域 SQLite)]
    A -->|Chat Completions| G[模型网关]
    G -. 仅 live .-> P[外部模型]
    A -->|轨迹、用量、格式校验| R[runs/]
```

Agent 与工具容器仅加入内部网络。Agent 无宿主目录、Docker socket、数据库和真实密钥挂载。工具容器只挂载一份数据库。真实模式只有模型网关持有提供商密钥。宿主机与 Docker 管理员属于信任边界。完整官方路径使用 IBM 默认权限模型，详情见[部署说明](docs/official.md)。

## 代码导航

| 路径 | 职责 |
|---|---|
| `vakra/` | 固定提交的 IBM Git 子模块，保留官方源码、环境和 Evaluator |
| `configs/` | 数据版本、文件摘要、UUID、MCP 配置与 Python 依赖版本 |
| `scripts/` | 宿主机调度、数据校验及官方 Make 目标封装 |
| `infra/`、`compose.yaml` | 镜像、角色权限、网关与仅在镜像内生效的兼容处理 |
| `tests/`、`.github/` | 回归测试、Linux CI 与 PR 模板 |
| `.state/`、`runs/` | 本地缓存与独立运行产物，禁止提交 |

正式任务的规则和提交要求以 [SemEval FAQ](https://sites.google.com/view/vakrasemeval2027/faqs) 为准。[公开训练集](https://huggingface.co/datasets/ibm-research/VAKRA)上的开发结果不代表比赛成绩。
