# 团队协作

1. 拉取 main 后运行 `make init`。使用独立分支，如 `feat/st3-sampling`、`fix/mcp-timeout`，每个 PR 聚焦一个变化。
2. 修改 Python 时补充可离线运行的回归测试。提交前执行 `make test`、`git diff --check`。改动编排、依赖或上游版本时执行 `make verify`。
3. 通过 PR 说明影响范围、复现命令及未验证的部分。实验对比固定模型 ID、任务 UUID、工具配置、版本、预算及 Judge，记录失败和重试。新增赛道单独提供清单与冒烟用例。
4. IBM 源码采用 Git 子模块。升级时显式检出目标 SHA，更新 configs/st2.json，审查 infra/compat.py 和工具校验摘要。不要直接提交上游工作区的临时修改。
5. 提交前检查 `git diff --cached --stat`。禁止上传密钥、SSH 配置、内部文档、原始输入、数据库、参考答案、模型日志和未脱敏实验产物。不要在 CI 或 PR 中调用真实模型。

依赖调整需同步检查 Linux CPU 安装、MCP 1.x 接口及工具校验。请勿用关闭 checksum 或覆盖评测器来修复版本不匹配。IBM 代码及数据遵循各自的许可与访问条件。
