# IBM 官方环境与评测

以子模块中的 [setup.md](https://github.com/IBM/vakra/blob/0e42cfd095692ea95248c8bd7afab963a0ba865b/setup.md)、[Makefile](https://github.com/IBM/vakra/blob/0e42cfd095692ea95248c8bd7afab963a0ba865b/Makefile) 和 [评测说明](https://github.com/IBM/vakra/blob/0e42cfd095692ea95248c8bd7afab963a0ba865b/evaluator/README.md) 为准。正式实验前记录当前提交与数据版本。ST1 组合数据操作，ST2 选择业务 API，ST3 跨调用传递实体，ST4 结合多轮历史和工具策略进行多源推理。

## 部署

在专用 Linux Docker 主机的项目根目录，逐步执行。默认完整数据约 30 GB，另需镜像、依赖和向量索引空间。ST4 的 ChromaDB 需要容器环境至少分配 8 GiB 内存。确认官方固定容器名 `capability_*` 和镜像名 `benchmark_environ` 不与同机实验冲突。

```bash
make init
make doctor
make official-install    # .venv + 官方 init、CPU Torch 和 Runner 依赖
make official-download   # 公共支持数据和 train
make official-build      # IBM docker/Dockerfile.unified
make official-test       # 镜像内文件、REST 和 MCP 握手
make official-up
make official-validate   # 查看各域连接数和工具数量
```

脚本将固定提交导出到 `.state/official/<SHA>/`，从该目录调用上游命令，避免将团队目录发送给镜像构建器。官方安装使用 venv 和 pip，宿主 MCP 限制在 1.x。官方统一镜像自行解析依赖，构建时还要访问模型仓库，构建结果不受 ST2 锁文件约束。遇到版本冲突请保留报错，在独立 PR 中评估补丁。完整路径没有纳入每次提交的轻量 CI。

官方下载器会优先使用受限数据访问权。本仓库清除常用 HF 令牌并指定独立的匿名缓存。不要在该缓存中登录。核对末尾提示与 `data/train/`。不要将测试集、参考输出或个人配置复制到 Git 子模块。停止服务用 `make official-stop`。

## 单任务运行

官方代码通过 `docker exec -i` 和容器内的 MCP 进程通信，Runner 所在账号具备 Docker 权限。只在受信任主机运行此路径。若必须严格阻止 Agent 访问宿主文件，请用根目录的隔离验证路径。以下用公开训练集 ST2 举例。

```bash
source .venv/bin/activate
export ROOT="$PWD"
export WORK="$ROOT/.state/official/$(git -C vakra rev-parse HEAD)"
cd "$WORK"
export PYTHONPATH="$WORK"
export CAPABILITY_2_DIR="$WORK/data/train/capability_2_dashboard_apis"
export MCP_VERIFY_CHECKSUMS=1
python benchmark_runner.py --capability_id 2 --domain beer_factory --list-tools
```

确认列出工具后再配置提供商。下面的调用会计费，执行前设置 VAKRA_BASE_URL 和 VAKRA_MODEL。官方 Runner 的迭代上限与网关的 HTTP 次数限制不同。

```bash
mkdir -p "$ROOT/runs"
RUN=$(mktemp -d "$ROOT/runs/official-st2.XXXXXXXX")
(
  export OPENAI_API_BASE="${VAKRA_BASE_URL:?}"
  read -rsp 'Provider key: ' OPENAI_API_KEY && echo
  export OPENAI_API_KEY
  python benchmark_runner.py --capability_id 2 --domain beer_factory \
    --max-samples-per-domain 1 --max-iterations 5 --provider openai \
    --model "${VAKRA_MODEL:?}" --output "$RUN"
)
python validate_output.py "$RUN/beer_factory.json"
```

Runner 默认读取 test。其他公开赛道按编号设置 `CAPABILITY_1_DIR`、`CAPABILITY_3_DIR`、`CAPABILITY_4_DIR`，分别指向 train 下的 capability_1_bi_apis、capability_3_multihop_reasoning、capability_4_multiturn。样本上限按领域生效，必须显式指定单一领域。ST1 还要核对任务 UUID 是否存在于工具映射里，缺失时停止并记录版本，禁止用参考答案填补执行输入。

## 评测

保持官方容器运行。先确认预测状态为 success。仅在独立评测步骤中读取参考答案，按照预测 UUID 从对应同版本公开集提取，避免把全领域缺失项混入单样本分数。以下承接上面的 WORK、ROOT、RUN，在同一 Bash 会话执行。也可将 RUN 指向已完成的真实隔离实验绝对目录。

```bash
cd "$WORK"
python "$ROOT/scripts/pair.py" "$RUN" "$CAPABILITY_2_DIR/output/beer_factory.json"
(
  read -rsp 'Judge key: ' API_KEY && echo
  export API_KEY
  python evaluator/evaluator.py \
    --capability_name capability_dashboard_apis --domains beer_factory \
    --gt_root "$RUN/eval/groundtruth" --pred_root "$RUN/eval/prediction" \
    --output "$RUN/eval/results.json"
)
```

核对 [Judge 配置](https://github.com/IBM/vakra/blob/0e42cfd095692ea95248c8bd7afab963a0ba865b/evaluator/judge.py) 的后端和模型，示例按官方 Groq 接口使用独立凭据。Evaluator 重放轨迹并检查答案正确性和工具依据。检查未匹配项、异常和 Judge 失败。ST4 策略检查需官方提供额外文件，缺失时标注评测不完整。禁止将 mock、仅通过 schema 的结果或部分评测称作官方成绩。
