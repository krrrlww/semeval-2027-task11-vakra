# 多任务对比实验

在已执行 `make build` 的 Linux 主机上运行。默认只发起本地模拟调用。每个组合对应一次独立容器实验，同组与跨组使用相同 UUID。模拟网关固定走一次工具调用，只验证执行链路，不能计算正确率。

## 选择模型与 Harness

[batch.json](../configs/batch.json) 的 `models` 是模型别名表。每个模型使用固定 `id` 或从 `id_env` 读取模型 ID。每个别名单独指定 `key_env` 和 `base_url_env`。仅填写环境变量名，密钥不得写入文件。支持 OpenAI 兼容 Chat Completions 与原生工具调用。

- `flash` 默认使用 deepseek-v4.1-flash-1017，读取 VAKRA_BASE_URL 和 DEEPSEEK_API_KEY。
- `other` 从 OTHER_MODEL_ID、OTHER_BASE_URL、OTHER_API_KEY 读取配置。可将它们指向同一服务商的另一个模型。
- `react` 保留上游 LangGraph ReAct。 `direct` 直接绑定模型原生工具，按模型指定的顺序执行并回传结果，无图编排。两者使用同一官方 Runner、工具校验、请求上限及预测格式。
- 增加 Harness 时在 [harnesses.py](../infra/harnesses.py) 实现 IBM AgentInterface 并注册工厂，更新 [batch.py](../scripts/batch.py) 的允许列表，运行 `make build` 与批量回归。

## 运行

```bash
# 付费实验，在 Bash 子 Shell 中输入密钥
(
  export VAKRA_BASE_URL='https://your-provider.example/v1'
  read -rsp 'Flash key: ' DEEPSEEK_API_KEY && echo
  export DEEPSEEK_API_KEY
  args="--live --limit 3 --seed 42 --workers 2 --harnesses react,direct --models flash"
  make plan ARGS="$args" && make batch ARGS="$args"
)
```

按 UUID 精选任务用 `--uuids a823e527d383-34a64fa8ab29,a823e527d383-9ab4c77ef1ca` 替换 `--limit`。支持 `--config path/to/file.json`。按种子排序后取前 N 条，输入文件顺序不影响抽样。工作线程数为 1–16，初次建议 2。每条轨迹独立建销容器，隔离开销不计入模型执行时长。

真实模式最多转发 5 × 任务数 × 模型数 × Harness 数次模型请求。单条失败时继续其他任务，整批结束返回非零状态。一次启动只运行选中的组合，不自动重试失败实验。

## 恢复与分析

```bash
# 使用原参数，附加打印出的批次目录；可改变并发数
make batch ARGS="--workers 1 --resume runs/batch-<id>"
```

对真实批次应重新设置凭据并保留 `--live`。计划不一致时拒绝续跑。跳过已成功且产物校验通过的组合，失败重跑留存新的 attempt 目录。不要同时对同一批次启动两次续跑。

- `plan.json` 记录实际模型、端点摘要、UUID、镜像标签及模式。
- `summary.csv` 每条轨迹一行。 `summary.json` 按模型与 Harness 统计执行成功和失败数、成功样本平均秒数及已上报 token；未计失败及历史重试费用。
- `<模型>/<Harness>/<UUID>/attempt-*/` 保存每次运行。 `<模型>/<Harness>/beer_factory.json` 合并本组成功预测。
- 进入[官方评测](official.md#评测)时，将 RUN 设为某个模型与 Harness 的绝对目录。配对脚本拒绝模拟批次、缺失任务和重复 UUID。执行通过率不等于官方 Task Success Rate。
