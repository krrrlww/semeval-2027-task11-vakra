# ST2 隔离实验

## 实验约定

- 固定 IBM 版本与公开数据版本见 [configs/st2.json](../configs/st2.json)。只下载一个领域的 input 和 SQLite；核验摘要后，从白名单字段重建一条任务。启动时只把这条任务送到 Agent 标准输入。
- Docker 镜像使用固定 Python 3.12 基础镜像摘要和依赖版本。工具容器仅加载 IBM 的 beer_factory 路由。Agent 使用官方 MCP 包装器、工具校验、Runner、ReAct 和输出校验器。镜像内将 ST1 专用 DataPeek 类型注解替换为 dict，并延迟导入未使用的向量检索依赖。子模块不落补丁。
- Agent 以非 root 身份运行，根文件系统只读，临时文件写入 tmpfs。启动时检查默认路由、密钥、Docker socket 和禁止挂载的目录。工具容器仅访问只读数据库。Compose 不发布宿主端口。真实模式下网关只接受固定模型的 Chat Completions 请求，禁止任意转发和重定向。任务内容、工具定义和工具响应将发送到指定提供商，运行前确认有权发送。
- Compose 项目名每次独立生成。临时容器在退出时清理，镜像与公开缓存保留。不要向任务提供任意执行命令、文件读写或 Docker 管理工具。

## 产物

每次运行创建 `runs/st2-<mode>-<UTC>-<id>/`。目录仅限本地访问。模型与工具响应可能包含业务信息。

| 文件 | 说明 |
|---|---|
| manifest.json | Git 版本、工作区状态、数据摘要、任务、模式、预算、执行状态 |
| beer_factory.json | 官方预测格式。仅把该文件用于配对 |
| beer_factory_tools.json | 可选与实际提供的工具列表 |
| run.log | 官方轨迹、工具参数与观察值 |
| usage.json | LangChain 汇总的提供商用量，缺失时不能记为 0 |
| runner.log、services.log | Runner 及容器运行诊断 |

`passed` 表示任务已完成工具调用、产生回答并通过格式检查。答案质量由独立 Evaluator 判断。Mock 使用规定工具回显结果，不进入指标统计。实验报告需区分工具异常、模型错误、限流和评测失败。

## 排查顺序

| 表现 | 下一步 |
|---|---|
| Docker 无法连接 | 核对 `docker info`、`docker compose version`。受限 Pod 请迁至已授权 Docker 主机，不自动降级至宿主运行 |
| SHA256 不符 | 检查下载源与固定版本。将损坏的单个缓存移出 .state/public 后重试 |
| SQLite I/O 错误 | 工作树与数据库放在 Linux 本地磁盘，避开不兼容 SQLite 锁的共享文件系统 |
| MCP 返回零工具 | 查看 runner.log、services.log；检查 mcp 1.x 和工具摘要。修改镜像后重新 make build |
| 真实调用失败 | 确认网关可读 secret、供应商支持 tools 和 Chat Completions、地址以版本路径结尾；检查模型 ID 和首个 HTTP 状态。不要把原始密钥贴入 issue |
| 进程被强制结束 | 使用 `docker compose ls` 核对本次独立项目名，仅清理本次项目，切勿全局 prune |

升级后请重新执行 `make verify`。历史服务器上使用本地子进程生成的结果与这里的容器实验分开保存。

真实模式需要本机 Linux Docker 引擎和可写的 `/dev/shm`。宿主进程在该内存文件系统的 0700 随机目录里创建短期密钥文件，仅显式挂载给网关。该文件对容器的非特权 UID 可读。正常退出或异常返回后删除，宿主 root 与 Docker 管理员仍能读取。若宿主进程被 SIGKILL，需检查本次遗留容器及临时目录。
