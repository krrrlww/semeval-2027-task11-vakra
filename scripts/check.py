"""Prepare pinned public data, verify IBM MCP services, optionally probe APIs."""

import argparse
import asyncio
import json
import logging
import os
import subprocess
import sys
from pathlib import Path

from scripts.common import (
    MCP,
    ROOT,
    TRACKS,
    config,
    data,
    folder,
    judge_config,
    model,
    redact,
    revision,
    select,
    write,
)


def deployment(c):
    return dict(ibm=revision(), revision=c["dataset"]["revision"], split=c["dataset"]["split"])


def prepare(c, work):
    from environment.configs import generate_task_1_tool_universe_mapping as mapping
    from huggingface_hub import HfApi, snapshot_download

    root = data(c)
    rev = c["dataset"]["revision"]
    repo = "ibm-research/VAKRA"
    marker = root / "public-files.json"
    if not marker.exists() or not intact(root):
        info = HfApi().dataset_info(repo, revision=rev, files_metadata=True, token=False)
        files = {
            f.rfilename: f.size
            for f in info.siblings
            if f.rfilename.startswith(("databases/", "indexed_documents/", "train/", "queries/"))
        }
        snapshot_download(
            repo,
            repo_type="dataset",
            revision=rev,
            token=False,
            local_dir=root,
            allow_patterns=list(files),
        )
        write(marker, files)
    if not intact(root):
        raise RuntimeError("Incomplete public snapshot")
    # Preload the official shortlister on the CPU before starting timed tasks.
    from agents.components.tool_shortlister import ToolShortlister

    ToolShortlister()
    link = work / "data"
    if link.is_symlink():
        link.unlink()
    link.symlink_to(root, target_is_directory=True)
    # The shipped ST1 mapping targets the gated split. Generate only tool configs
    # with IBM's script, before any agent process starts. Never mount output/.
    if c["dataset"]["split"] == "train":
        mapping.REPO_ROOT = work
        mapping.OUTPUT_DIRS_GLOB = "data/train/capability_1_bi_apis/output"
        mapping.generate_mapping()
    (work / "environment/configs/mcp_tool_universe_id_mapping.yaml").chmod(0o644)
    write(work / "deployment.json", deployment(c))


def intact(root):
    manifest = root / "public-files.json"
    if not manifest.is_file():
        return False
    sizes = json.loads(manifest.read_text())
    return bool(sizes) and all(
        (root / f).is_file() and (root / f).stat().st_size == n for f, n in sizes.items()
    )


async def services(c, setup=False):
    from benchmark.mcp_client import create_client_and_connect, load_mcp_config
    from environment.tool_checksums import verify_checksum

    logging.disable(logging.WARNING)
    import benchmark_runner  # noqa: F401
    from evaluator import evaluator  # noqa: F401

    state = ROOT / ".state/deployed.json"
    if not state.exists() or json.loads(state.read_text()) != deployment(c):
        raise RuntimeError("IBM revision, split or dataset changed. Run make setup.")

    if not intact(data(c)):
        raise RuntimeError("Public data missing or incomplete. Run make setup.")
    cfg = load_mcp_config(str(MCP))
    for st in TRACKS:
        state = subprocess.check_output(
            ["docker", "inspect", "-f", "{{.State.Running}}", cfg[st].container_name], text=True
        )
        if state.strip() != "true":
            raise RuntimeError(f"ST{st} container is down")
    tasks = select(c)
    seen = set()
    for st, item in tasks:
        domain = item.domain
        if (
            c["dataset"]["split"] == "train"
            and not (folder(c, st) / "output" / f"{domain}.json").is_file()
        ):
            raise FileNotFoundError(f"Missing ST{st}/{domain} reference file")
        if (st, domain) in seen:
            continue
        seen.add((st, domain))
        for retry in range(12 if setup else 1):
            try:
                async with (
                    asyncio.timeout(90),
                    create_client_and_connect(cfg[st], domain) as client,
                ):
                    tools = (await client.list_tools()).tools
                    if not tools:
                        raise RuntimeError("Empty tool list")
                    verify_checksum(st, domain, tools)
                    if st == 1:
                        result = await client.call_tool("get_data", {"tool_universe_id": item.uuid})
                        if (
                            result.isError
                            or not result.content
                            or "handle" not in result.content[0].text
                        ):
                            raise RuntimeError(f"ST1 mapping unavailable for {item.uuid}")
                print(f"ST{st}/{domain}: {len(tools)} MCP tools")
                break
            except Exception:
                if not setup or retry == 11:
                    raise
                await asyncio.sleep(5)
    return tasks


def probe(c):
    from judge import ChatGroq, ChatRits

    print("真实 API 检查：每个模型请求一次工具调用，Judge 请求一次短回答，可能计费。", flush=True)

    def ping(value: str) -> str:
        """Return the supplied string."""
        return value

    opts = judge_config(c)
    opts["params"] = {"max_retries": 0, "timeout": 60}
    for alias in c["models"]:
        llm = model(alias)
        msg = llm.bind_tools([ping]).invoke("Call ping once with value 'ok'.", max_tokens=256)
        if not msg.tool_calls or msg.tool_calls[0]["name"] != "ping":
            raise RuntimeError(f"{alias} did not return a tool call")
        print(f"{alias}: tool calling OK")
    judge = (ChatGroq if opts["backend"] == "groq" else ChatRits)(opts)
    if not judge.invoke("Reply OK", max_tokens=128).content:
        raise RuntimeError("Judge returned an empty answer")
    print("Judge API OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepare", type=Path)
    parser.add_argument("--services", action="store_true")
    args = parser.parse_args()
    try:
        c = config()
        if args.prepare:
            prepare(c, args.prepare)
        else:
            if sys.version_info < (3, 11):
                raise RuntimeError("Python 3.11+ required")
            subprocess.run(["docker", "compose", "version"], check=True)
            asyncio.run(services(c, args.services))
            if not args.services and os.getenv("API", "1") == "1":
                probe(c)
            if 4 in c["dataset"]["subtasks"] and not c["evaluation"]["policy_judge"]:
                print("ST4: Policy Judge 未配置，评测不完整。")
    except Exception as exc:
        sys.exit(redact(f"{type(exc).__name__}: {exc}"))
