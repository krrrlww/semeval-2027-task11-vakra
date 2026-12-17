# VAKRA-Advanced · SemEval 2027 Task 11

> What is the name of the root beer brand that has the longest history?

这是 ST2 的一道题。模型能看到 124 个工具。换一套 Harness，它还会选同一个工具吗？要多走几步？

这个仓库用同一批题对比两种执行方式。**`react`** 用 IBM 的 LangGraph ReAct，**`direct`** 让模型直接选工具，按顺序执行，再把结果交回模型。批量实验目前覆盖 `beer_factory` 的 36 道公开训练题。四个赛道的完整环境见 [IBM 部署与评测](docs/official.md)。

## 第一次跑

Linux 上需要 Git、Make、Python 3.11+ 和 Docker Compose v2。首次构建会下载镜像、依赖和这个领域的数据。

```bash
git clone --recurse-submodules https://github.com/krrrlww/semeval-2027-task11-vakra.git
cd semeval-2027-task11-vakra
make build
make batch
```

默认抽 3 道题，每题跑两遍，分别用 `react` 和 `direct`。这 6 次运行会查真实数据库，但模型由脚本模拟，不花 API 额度。要比较模型表现，请先[配置模型接口](docs/batch.md#配置模型接口)。

## 换模型、换 Harness

临时改实验就传参数。常用的组合写进 [configs/batch.json](configs/batch.json)，不用重建镜像。

```bash
# 先看两套模型、两种 Harness 会跑哪 5 道题
make plan ARGS="--models flash,other --harnesses react,direct --limit 5"

# 只用 Flash 对比两种 Harness。下面这行会调用付费 API
make batch ARGS="--live --models flash --harnesses react,direct --limit 5 --workers 2"
```

只想复现开头那道题？把 `--limit 5` 换成 `--uuids a823e527d383-34a64fa8ab29`。

## 看结果

终端会打印本次的 `runs/batch-…/` 目录。先打开 **`summary.csv`**，按 UUID 找到同一道题的两行，比较工具调用次数、耗时和 token 用量。想知道差异出在哪一步，就看对应目录里的 `run.log`。

`passed` 只表示执行和格式检查通过。判断答案是否正确、是否有工具返回值支持，需要再跑 [Evaluator](docs/official.md#评测)。

[断点续跑](docs/batch.md#恢复与分析) · [容器隔离与排障](docs/experiments.md) · [Harness 源码](infra/harnesses.py) · [协作约定](CONTRIBUTING.md) · [赛题官网](https://sites.google.com/view/vakrasemeval2027)
