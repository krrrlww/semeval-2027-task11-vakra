"""Run the same sampled tasks through IBM's runner for each model and harness."""

import asyncio
import csv
import fcntl
import hashlib
import json
import logging
import os
import subprocess
import sys
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import yaml
from langchain_core.callbacks import BaseCallbackHandler

from harnesses import HARNESS
from scripts.check import services
from scripts.common import MCP, ROOT, config, credentials, model, redact, revision, write


class Trace(BaseCallbackHandler):
    """Count provider invocations, including failed ones; retain partial model responses."""

    raise_error = True
    run_inline = True

    def __init__(self, limit):
        self.limit = limit
        self.calls = []

    def on_chat_model_start(self, serialized, messages, **kwargs):
        if len(self.calls) >= self.limit:
            raise RuntimeError("Model call limit reached")
        self.calls.append({"input": [{"role": m.type, "content": m.content} for m in messages[0]]})

    def on_llm_end(self, response, **kwargs):
        m = response.generations[0][0].message
        self.calls[-1].update(content=m.content, tools=m.tool_calls, usage=m.usage_metadata)

    def on_llm_error(self, error, **kwargs):
        if self.calls:
            self.calls[-1]["error"] = str(error)


async def execute(st, item, llm, cfg, rt, path):
    import benchmark_runner as runner
    from benchmark.runner_helpers import BenchmarkResult

    trace = Trace(rt["max_model_calls"])
    log = []
    start = time.monotonic()
    try:
        async with asyncio.timeout(rt["timeout"]):
            rows = await runner.run_benchmark_for_domain(
                item.domain,
                [item],
                cfg,
                st,
                llm.model_copy(update={"callbacks": [trace]}),
                top_k_tools=128,
                max_iterations=rt["max_iterations"],
                tlog=log.append,
            )
        if not rows:
            raise RuntimeError("MCP returned no result: " + " ".join(log[-2:]))
        result = rows[0]
    except Exception as exc:
        result = BenchmarkResult(
            uuid=item.uuid,
            domain=item.domain,
            query=item.query,
            turn_id=item.turn_id,
            status="error",
            error=f"{type(exc).__name__}: {exc}",
            duration_s=time.monotonic() - start,
        )
    usage = [r["usage"] for r in trace.calls if r.get("usage")]
    stats = {
        "uuid": item.uuid,
        "domain": item.domain,
        "status": result.status,
        "error": result.error,
        "seconds": time.monotonic() - start,
        "model_calls": len(trace.calls),
        "tool_calls": len(result.tool_calls),
    }
    for k in ("input_tokens", "output_tokens", "total_tokens"):
        stats[k] = sum(u.get(k, 0) for u in usage) if usage else None
    write(
        path,
        {
            "task": asdict(item),
            "calls": trace.calls,
            "result": asdict(result),
            "usage": stats,
            "runner": log if result.status == "error" else [],
        },
    )
    print(f"ST{st} {item.uuid} {result.status}", flush=True)


def aggregate(root, c, tasks):
    from benchmark.runner_helpers import BenchmarkResult, save_results_ground_truth

    rows = []
    for alias in c["models"]:
        for harness in c["harnesses"]:
            for st in c["dataset"]["subtasks"]:
                dst = root / alias / harness / f"st{st}"
                records = [
                    json.loads((dst / "trajectories" / f"{i.uuid}.json").read_text())
                    for s, i in tasks
                    if s == st
                ]
                save_results_ground_truth(
                    [BenchmarkResult(**r["result"]) for r in records], dst / "predictions"
                )
                write(dst / "usage.json", [r["usage"] for r in records])
                rows.extend(
                    dict(model=alias, harness=harness, subtask=st, **r["usage"]) for r in records
                )
    with (root / "summary.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    passed = sum(r["status"] == "success" for r in rows)
    write(
        root / "summary.json",
        dict(tasks=len(rows), executed=passed, execution_rate=passed / len(rows)),
    )
    print(f"程序执行成功 {passed}/{len(rows)}，尚未评测。")
    return passed == len(rows)


async def main():
    import benchmark_runner as runner
    from benchmark.mcp_client import load_mcp_config

    logging.disable(logging.WARNING)
    c = config()
    tasks = await services(c)
    rt = c["runtime"]
    runner.AGENT_TIMEOUT_SECONDS = rt["timeout"]
    clients = {a: model(a) for a in c["models"]}
    selected = [dict(st=s, domain=i.domain, uuid=i.uuid) for s, i in tasks]
    meta = {
        "code": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "ibm": revision(),
        "dataset": c["dataset"]["revision"],
        "models": {},
    }
    for alias in clients:
        name, url, _ = credentials(alias)
        meta["models"][alias] = dict(
            id=name, endpoint_hash=hashlib.sha256(url.encode()).hexdigest()
        )
    resume = os.getenv("RUN")
    root = (
        Path(resume).resolve()
        if resume
        else ROOT
        / "runs"
        / (c["experiment"]["name"] + datetime.now().strftime("_%Y%m%d_%H%M%S_%f"))
    )
    if not resume:
        root.mkdir(parents=True)
        (root / "config.yaml").write_text(yaml.safe_dump(c, sort_keys=False))
        write(root / "tasks.json", selected)
        write(root / "versions.json", meta)
    elif (
        config(root / "config.yaml") != c
        or json.loads((root / "tasks.json").read_text()) != selected
        or json.loads((root / "versions.json").read_text()) != meta
    ):
        raise ValueError("Resume configuration or versions differ")
    if resume and (root / "judge.json").exists():
        raise ValueError(
            "This run has evaluation checkpoints. Start a new run to avoid stale scores."
        )
    print(f"RUN={root}", flush=True)
    cfg = load_mcp_config(str(MCP))
    sem = asyncio.Semaphore(rt["concurrency"])

    async def one(st, item):
        folder = dst / f"st{st}" / "trajectories"
        path = folder / f"{item.uuid}.json"
        if path.exists():
            if json.loads(path.read_text())["result"]["status"] == "success":
                return
            path.rename(folder / f"{item.uuid}.{time.time_ns()}.failed.json")
        async with sem:
            await execute(st, item, llm, cfg[st], rt, path)

    with (root / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for alias, llm in clients.items():
            for harness in c["harnesses"]:
                dst = root / alias / harness
                runner._get_agent = HARNESS[harness]()
                await asyncio.gather(*(one(st, item) for st, item in tasks))
        return aggregate(root, c, tasks)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        sys.exit(0 if asyncio.run(main()) else 1)
    except Exception as e:
        sys.exit(redact(f"{type(e).__name__}: {e}"))
