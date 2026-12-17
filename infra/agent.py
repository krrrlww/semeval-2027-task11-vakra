"""Run the unmodified ReAct loop and return only named artifacts on stdout."""

import contextlib
import json
import os
import subprocess
import sys
from pathlib import Path

from langchain_core.callbacks.usage import get_usage_metadata_callback


def verify_boundary():
    if os.getuid() == 0 or not os.statvfs("/").f_flag & os.ST_RDONLY:
        raise RuntimeError("Agent requires non-root and read-only rootfs")
    for path in (
        "/app/db",
        "/app/data",
        "/app/evaluator",
        "/app/sample_data",
        "/run/secrets/provider_key",
        "/var/run/docker.sock",
        "/app/.git",
    ):
        if Path(path).exists():
            raise RuntimeError(f"Unexpected mount: {path}")
    if (
        "DEEPSEEK_API_KEY" in os.environ
        or os.getenv("OPENAI_API_KEY") != "internal-placeholder"
    ):
        raise RuntimeError("Provider key must stay outside the agent")
    if any(
        row.split()[1] == "00000000"
        for row in Path("/proc/net/route").read_text().splitlines()[1:]
    ):
        raise RuntimeError("Unexpected default IPv4 route")


def main():
    verify_boundary()
    task = json.load(sys.stdin)
    inputs = Path("/tmp/task/input")
    inputs.mkdir(parents=True)
    (inputs / "beer_factory.json").write_text(json.dumps([task]))
    out = Path("/tmp/output")
    sys.argv = [
        "benchmark_runner.py",
        "--capability_id",
        "2",
        "--domain",
        "beer_factory",
        "--max-samples-per-domain",
        "1",
        "--max-iterations",
        "5",
        "--mcp-config",
        "mcp.yaml",
        "--provider",
        "openai",
        "--model",
        os.environ["MODEL"],
        "--output",
        str(out),
    ]
    with contextlib.redirect_stdout(sys.stderr), get_usage_metadata_callback() as usage:
        import benchmark_runner
        from harnesses import install

        install(benchmark_runner, os.environ.get("HARNESS", "react"))
        benchmark_runner.main()
    result = out / "beer_factory.json"
    subprocess.run(
        [sys.executable, "validate_output.py", result], check=True, stdout=sys.stderr
    )
    artifacts = {
        name: (out / name).read_text()
        for name in ("beer_factory.json", "beer_factory_tools.json", "run.log")
    }
    artifacts["usage.json"] = json.dumps(usage.usage_metadata, indent=2)
    print(json.dumps(artifacts))


if __name__ == "__main__":
    main()
