"""Paths, experiment inputs and API configuration shared by the four commands."""

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

import yaml
from dotenv import dotenv_values

from harnesses import HARNESS

ROOT = Path(__file__).resolve().parents[1]
IBM = ROOT / "vakra"
MCP = IBM / "benchmark/mcp_connection_config.yaml"
TRACKS = {1: "bi_apis", 2: "dashboard_apis", 3: "multihop_reasoning", 4: "multiturn"}
ENV = dotenv_values(ROOT / ".env", interpolate=False)
os.environ.update(
    PYTHON_DOTENV_DISABLED="1", LANGCHAIN_TRACING_V2="false", LANGSMITH_TRACING="false"
)
# Upstream uses both absolute package imports and evaluator-local imports.
sys.path.extend([str(IBM), str(IBM / "evaluator")])


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(redact(json.dumps(obj, ensure_ascii=False, indent=2, default=str)) + "\n")
    tmp.replace(path)


def redact(text):
    for k, v in {**ENV, **os.environ}.items():
        if (k == "API_KEY" or k.endswith("_API_KEY")) and v:
            text = text.replace(v, "[redacted]")
    return text


def count(cfg, st):
    n = cfg["dataset"]["samples_per_subtask"]
    return n[st] if isinstance(n, dict) else n


def config(path=ROOT / "config.yaml"):
    c = yaml.safe_load(path.read_text())
    if re.search(r"(?i)(api_key|password|secret|token|base_url)\s*:", path.read_text()):
        raise ValueError("Store credentials and endpoints in .env only")
    d = c["dataset"]
    if d["split"] not in ("train", "test") or not re.fullmatch("[0-9a-f]{40}", d["revision"]):
        raise ValueError("Expected train/test and an immutable dataset revision")
    for seq in (c["models"], c["harnesses"], d["subtasks"]):
        if not isinstance(seq, list) or not seq or len(seq) != len(set(seq)):
            raise ValueError("Choose non-empty, unique lists of models, harnesses and subtasks")
    for name in [c["experiment"]["name"], *c["models"]]:
        if not re.fullmatch("[A-Za-z][A-Za-z0-9_]*", name):
            raise ValueError("Invalid experiment or model alias")
    if set(c["harnesses"]) - HARNESS.keys():
        raise NotImplementedError(f"Available harnesses: {list(HARNESS)}")
    if set(d["subtasks"]) - TRACKS.keys() or set(d["domains"]) - TRACKS.keys():
        raise ValueError("Subtask keys must be integers 1..4")
    for domains in d["domains"].values():
        if not isinstance(domains, list) or not domains or len(domains) != len(set(domains)):
            raise ValueError("Use nonempty domain lists")
    limits = [count(c, s) for s in d["subtasks"]]
    limits += [
        c["runtime"][k] for k in ("concurrency", "max_iterations", "timeout", "max_model_calls")
    ]
    if any(type(x) is not int or x < 1 for x in limits + [c["evaluation"]["concurrency"]]):
        raise ValueError("Counts, concurrency and timeouts must be positive integers")
    if c["evaluation"]["backend"] not in ("groq", "rits"):
        raise ValueError("Unknown IBM judge backend")
    return c


def data(c):
    return ROOT / "data" / c["dataset"]["revision"]


def folder(c, st):
    return data(c) / c["dataset"]["split"] / f"capability_{st}_{TRACKS[st]}"


def select(c):
    from benchmark.runner_helpers import CAPABILITY_PATHS, load_benchmark_data

    selected = []
    for st in c["dataset"]["subtasks"]:
        path = folder(c, st)
        CAPABILITY_PATHS[st] = str(path)
        domains = c["dataset"]["domains"].get(st)
        available = {p.stem for p in (path / "input").glob("*.json")}
        if not available or set(domains or []) - available:
            raise ValueError(f"ST{st}: missing inputs or unknown domains in {path}")
        items, _ = load_benchmark_data(st, domains=domains)
        if len({i.uuid for i in items}) != len(items) or len(items) < count(c, st):
            raise ValueError(f"ST{st}: duplicate UUIDs or insufficient tasks ({len(items)})")
        for item in items:
            if (
                item.domain not in available
                or not re.fullmatch(r"[\w-]+", item.uuid)
                or not item.query
            ):
                raise ValueError(f"Invalid ST{st} record")
        seed = c["experiment"]["seed"]
        items.sort(key=lambda i: hashlib.sha256(f"{seed}:{st}:{i.uuid}".encode()).digest())
        selected.extend((st, i) for i in items[: count(c, st)])
    return selected


def credentials(alias):
    def get(field):
        k = f"{alias.upper()}_{field}"
        value = os.getenv(k) or ENV.get(k)
        if not value:
            raise ValueError(f"Missing {k} in .env")
        return value

    url = get("BASE_URL").rstrip("/")
    parsed = urlsplit(url)
    if (
        not parsed.hostname
        or parsed.username
        or parsed.query
        or parsed.fragment
        or parsed.scheme != "https"
    ):
        raise ValueError(f"Use an HTTPS base URL without credentials for {alias}")
    return get("MODEL_ID"), url, get("API_KEY")


def model(alias):
    # IBM's factory ignores base_url/max_retries. Use the same LangChain classes
    # with explicit per-client endpoints and no hidden request retries.
    from langchain_anthropic import ChatAnthropic
    from langchain_openai import ChatOpenAI

    name, url, key = credentials(alias)
    var = alias.upper() + "_PROVIDER"
    cls = {"openai": ChatOpenAI, "anthropic": ChatAnthropic}.get(os.getenv(var) or ENV.get(var))
    if cls is None:
        raise ValueError(f"Unsupported {var}")
    return cls(model=name, api_key=key, base_url=url, temperature=0, max_retries=0, timeout=90)


def judge_config(c):
    name, url, key = credentials("judge")
    backend = c["evaluation"]["backend"]
    os.environ["JUDGE_BACKEND"] = backend
    os.environ["API_KEY" if backend == "groq" else "RITS_API_KEY"] = key
    return dict(backend=backend, model_name=name, end_point=url.removesuffix("/v1"))


def revision():
    return subprocess.check_output(["git", "-C", IBM, "rev-parse", "HEAD"], text=True).strip()
