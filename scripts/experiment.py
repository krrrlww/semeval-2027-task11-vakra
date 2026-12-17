"""Host orchestration. Only Docker containers execute tasks."""

import argparse
import hashlib
import json
import os
import secrets
import subprocess
import tempfile
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = json.loads((ROOT / "configs/st2.json").read_text())
PUBLIC = ROOT / ".state/public"
ARTIFACTS = {"beer_factory.json", "beer_factory_tools.json", "usage.json", "run.log"}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare():
    PUBLIC.mkdir(parents=True, exist_ok=True)
    for name, checksum in SPEC["files"].items():
        dest = PUBLIC / Path(name).name
        if dest.exists():
            if digest(dest) != checksum:
                raise ValueError(f"Wrong SHA256. Move aside and retry: {dest}")
            continue
        url = f"https://huggingface.co/datasets/ibm-research/VAKRA/resolve/{SPEC['dataset']}/{name}"
        with tempfile.TemporaryDirectory(dir=PUBLIC) as tmp:
            path = Path(tmp) / dest.name
            with urllib.request.urlopen(url, timeout=60) as response:
                path.write_bytes(response.read(8 * 1024 * 1024))
            if digest(path) != checksum:
                raise ValueError(f"Wrong SHA256: {name}")
            path.chmod(0o644)
            path.replace(dest)
    return select(json.loads((PUBLIC / "beer_factory.json").read_text()))


def select(rows, uuid=SPEC["uuid"]):
    (row,) = [r for r in rows if r["uuid"] == uuid]
    if row["domain"] != SPEC["domain"] or row["num_turns"] != 1:
        raise ValueError("Unexpected task")
    (turn,) = row["dialogue"]["turns"]
    if not isinstance(turn["query"], str) or not turn["query"].strip():
        raise ValueError("Missing query")
    return {
        "uuid": row["uuid"],
        "domain": row["domain"],
        "num_turns": 1,
        "dialogue": {"turns": [{"turn_id": turn["turn_id"], "query": turn["query"]}]},
    }


def verify(files, task, offline):
    if set(files) != ARTIFACTS or not all(isinstance(x, str) for x in files.values()):
        raise ValueError("Unexpected artifacts")
    (row,) = json.loads(files["beer_factory.json"])
    (turn,) = row["output"]
    if (
        row["status"] != "success"
        or row["uuid"] != task["uuid"]
        or row["domain"] != task["domain"]
        or turn["query"] != task["dialogue"]["turns"][0]["query"]
        or not turn["sequence"]["tool_call"]
        or not turn["answer"]
    ):
        raise ValueError("Run failed or incomplete; see runner.log")
    if offline:
        if turn["sequence"]["tool_call"][0]["name"] != "get_first_brewed_brand":
            raise ValueError("Mock tool round trip failed")
        if not json.loads(turn["answer"]).get("brand_name"):
            raise ValueError("Empty tool observation")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def image_tag():
    """Changing an image input must invalidate the local tag, even across branches."""
    fingerprint = hashlib.sha256(SPEC["upstream"].encode())
    for name in (
        "infra/Dockerfile",
        "infra/*.py",
        "configs/*.yaml",
        "configs/*.txt",
        "infra/Dockerfile.dockerignore",
    ):
        for path in sorted(ROOT.glob(name)):
            fingerprint.update(path.name.encode())
            fingerprint.update(path.read_bytes())
    return fingerprint.hexdigest()[:16]


def check_source():
    if not (ROOT / "vakra/benchmark_runner.py").is_file():
        raise RuntimeError("Run git submodule update --init --recursive")
    if git("-C", "vakra", "rev-parse", "HEAD") != SPEC["upstream"] or git(
        "-C", "vakra", "status", "--porcelain", "--untracked-files=no"
    ):
        raise RuntimeError("Expected a clean pinned IBM checkout")


@contextmanager
def gateway_secret(key):
    """Only the gateway gets a read-only file. Its parent is owner-only on tmpfs."""
    if not key:
        yield None
        return
    with tempfile.TemporaryDirectory(prefix="vakra-", dir="/dev/shm") as folder:
        secret = Path(folder) / "provider_key"
        secret.write_text(key)
        secret.chmod(0o444)  # UID 65532 in the container, private 0700 parent on host
        yield str(secret)


def run(mode):
    key = os.environ.get("DEEPSEEK_API_KEY", "") if mode == "live" else ""
    with gateway_secret(key) as secret_path:
        execute(mode, secret_path)


def execute(mode, secret_path, *, task=None, out=None, harness="react", profile=None):
    check_source()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    name = f"st2-{mode}-{stamp}-{secrets.token_hex(4)}"
    compose = [
        "docker",
        "compose",
        "--env-file",
        "/dev/null",
        "-p",
        name.lower(),
        "-f",
        "compose.yaml",
    ]
    env = os.environ.copy()
    env["VAKRA_TAG"] = image_tag()
    env["VAKRA_HARNESS"] = harness
    env["VAKRA_MOCK_MODEL"] = "offline-test"
    if profile:
        if mode == "live":
            env["VAKRA_MODEL"] = profile["model"]
            env["VAKRA_BASE_URL"] = profile["url"]
        else:
            env["VAKRA_MOCK_MODEL"] = profile["model"]
    for k in list(env):
        if k.endswith("_API_KEY"):
            env.pop(k)
    if mode == "live":
        if (
            not secret_path
            or not env.get("VAKRA_MODEL")
            or not env.get("VAKRA_BASE_URL")
        ):
            raise ValueError("Set VAKRA_MODEL, VAKRA_BASE_URL and DEEPSEEK_API_KEY")
        env["VAKRA_KEY_FILE"] = secret_path
        compose += ["-f", "infra/live.yaml"]

    def dc(*args, **kwargs):
        return subprocess.run(
            [*compose, *args], cwd=ROOT, env=env, check=True, **kwargs
        )

    subprocess.run(
        ["docker", "info", "--format", "{{.ServerVersion}}"], check=True, env=env
    )
    dc("version")
    if mode == "doctor":
        dc("config", "--quiet")
        return
    task = task or prepare()
    if mode == "build":
        dc("build")
        return
    out = out or ROOT / "runs" / name
    out.mkdir(parents=True, mode=0o700, exist_ok=True)
    print(f"Artifacts: {out}", flush=True)
    manifest = dict(
        SPEC,
        uuid=task["uuid"],
        harness=harness,
        mode=mode,
        started_utc=stamp,
        status="failed",
        project=git("rev-parse", "HEAD"),
        image_tag=env["VAKRA_TAG"],
        dirty=bool(git("status", "--porcelain")),
        model=env.get("VAKRA_MODEL") if mode == "live" else env["VAKRA_MOCK_MODEL"],
        max_iterations=5,
        request_limit=5,
        evaluated=False,
    )
    try:
        images = dc(
            "config", "--images", text=True, capture_output=True
        ).stdout.splitlines()
        ids = subprocess.check_output(
            ["docker", "image", "inspect", "--format", "{{.Id}}", *images],
            env=env,
            text=True,
        ).splitlines()
        manifest["images"] = dict(zip(images, ids, strict=True))
        dc(
            "up",
            "-d",
            "--no-build",
            "--pull",
            "never",
            "--wait",
            "--wait-timeout",
            "90",
            "tools",
            "gateway",
            timeout=120,
        )
        with (out / "runner.log").open("w") as log:
            proc = dc(
                "run",
                "--rm",
                "--no-deps",
                "-T",
                "agent",
                text=True,
                input=json.dumps(task),
                stdout=subprocess.PIPE,
                stderr=log,
                timeout=240,
            )
        files = json.loads(proc.stdout)
        for path in ARTIFACTS:
            (out / path).write_text(files[path])
        verify(files, task, mode == "smoke")
        manifest["status"] = "passed"
        print("Execution and schema checks passed. No judge score.")
    finally:
        (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        with (out / "services.log").open("w") as log:
            subprocess.run(
                [*compose, "logs", "--no-color"],
                cwd=ROOT,
                env=env,
                stdout=log,
                stderr=log,
            )
        dc("down", "--timeout", "5", "--remove-orphans")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["doctor", "data", "build", "smoke", "live"])
    mode = parser.parse_args().mode
    if mode == "data":
        print("Verified task", prepare()["uuid"])
    else:
        run(mode)
