"""Compare harnesses and model profiles on identical, pinned ST2 inputs."""

import argparse
import csv
import fcntl
import hashlib
import json
import os
import re
import secrets
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from itertools import product
from pathlib import Path

from infra.gateway import target
from scripts import experiment as exp


def split(value):
    return [s.strip() for s in value.split(",")]


def parse(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=exp.ROOT / "configs/batch.json")
    parser.add_argument("--models", type=split, help="comma-separated profile names")
    parser.add_argument("--harnesses", type=split, help="react,direct")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--limit", type=int)
    group.add_argument("--uuids", type=split)
    parser.add_argument("--workers", type=int)
    parser.add_argument("--seed", type=int)
    parser.add_argument(
        "--live", action="store_true", help="billable; default is a mock model"
    )
    parser.add_argument(
        "--plan", action="store_true", help="list jobs without Docker or API calls"
    )
    parser.add_argument(
        "--resume", type=Path, help="retry only unfinished cases from an identical plan"
    )
    return parser.parse_args(argv)


def choose(rows, limit, seed, uuids):
    ids = [row["uuid"] for row in rows]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate UUIDs in dataset")
    if uuids is None:
        if not 1 <= limit <= len(ids):
            raise ValueError(f"limit must be 1..{len(ids)}")
        uuids = sorted(
            ids, key=lambda uid: hashlib.sha256(f"{seed}:{uid}".encode()).digest()
        )[:limit]
    if not uuids or len(set(uuids)) != len(uuids) or not set(uuids) <= set(ids):
        raise ValueError("Empty, unknown or duplicate UUIDs")
    return [exp.select(rows, uid) for uid in uuids]


def profiles(config, names, live):
    result = {}
    for name in names:
        if (
            not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]*", name)
            or name not in config
            or name in result
        ):
            raise ValueError(f"Invalid or duplicate model profile: {name}")
        spec = config[name]
        if set(spec) - {"id", "id_env", "base_url_env", "key_env"}:
            raise ValueError("Use environment variable names for credentials")
        if not live:
            result[name] = {"model": "mock-" + name}
            continue
        model = spec.get("id") or os.environ.get(spec.get("id_env", ""))
        url = os.environ.get(spec["base_url_env"], "")
        if not model or not url or not os.environ.get(spec["key_env"]):
            raise ValueError(
                f"Missing model ID, {spec['base_url_env']} or {spec['key_env']} for {name}"
            )
        target(url)
        result[name] = {"model": model, "url": url, "key_env": spec["key_env"]}
    if not result:
        raise ValueError("Select at least one model")
    return result


def save(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(path)


def case(root, mode, profile, alias, harness, task):
    folder = root / alias / harness / task["uuid"]
    folder.mkdir(parents=True, exist_ok=True)
    done = folder / "success.json"
    if done.exists():
        previous = json.loads(done.read_text())
        output = folder / previous["attempt"]
        exp.verify(
            {f: (output / f).read_text() for f in exp.ARTIFACTS}, task, mode == "smoke"
        )
        return previous
    attempt = Path(tempfile.mkdtemp(prefix="attempt-", dir=folder))
    info = dict(
        profile=alias,
        model=profile["model"],
        harness=harness,
        uuid=task["uuid"],
        attempt=attempt.name,
        status="failed",
        error="",
        duration_s=None,
        tools=None,
        tokens=None,
    )
    try:
        with exp.gateway_secret(
            os.environ[profile["key_env"]] if mode == "live" else ""
        ) as secret:
            exp.execute(
                mode, secret, task=task, out=attempt, harness=harness, profile=profile
            )
        (prediction,) = json.loads((attempt / "beer_factory.json").read_text())
        usage = json.loads((attempt / "usage.json").read_text())
        info.update(
            status="passed",
            duration_s=prediction["duration_s"],
            tools=len(prediction["output"][0]["sequence"]["tool_call"]),
            tokens=sum(v["total_tokens"] for v in usage.values()) if usage else None,
        )
        save(done, info)
    except Exception as exc:
        info.update(status="failed", error=type(exc).__name__)
        save(attempt / "failure.json", info)
    return info


def summarize(root, records, plan):
    records = sorted(records, key=lambda r: (r["profile"], r["harness"], r["uuid"]))
    with (root / "summary.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    groups = {}
    for row in records:
        key = (row["profile"], row["harness"])
        groups.setdefault(key, []).append(row)
    stats = {}
    for (alias, harness), rows in groups.items():
        good = [r for r in rows if r["status"] == "passed"]
        predictions = []
        for r in good:
            path = (
                root / alias / harness / r["uuid"] / r["attempt"] / "beer_factory.json"
            )
            predictions.extend(json.loads(path.read_text()))
        save(
            root / alias / harness / "manifest.json",
            dict(plan, profile=alias, harness=harness, evaluated=False),
        )
        save(root / alias / harness / "beer_factory.json", predictions)
        stats[f"{alias}/{harness}"] = dict(
            passed=len(good),
            failed=len(rows) - len(good),
            mean_seconds=round(sum(r["duration_s"] for r in good) / len(good), 3)
            if good
            else None,
            reported_tokens=sum(r["tokens"] for r in good if r["tokens"] is not None)
            if any(r["tokens"] is not None for r in good)
            else None,
        )
    save(root / "summary.json", stats)
    print(json.dumps(stats, indent=2))
    return all(row["status"] == "passed" for row in records)


def main(argv=None):
    args = parse(argv)
    cfg = json.loads(args.config.read_text())
    workers = args.workers if args.workers is not None else cfg["workers"]
    if not 1 <= workers <= 16:
        raise ValueError("workers must be 1..16")
    harnesses = args.harnesses or cfg["harnesses"]
    if (
        not harnesses
        or len(set(harnesses)) != len(harnesses)
        or not set(harnesses) <= {"direct", "react"}
    ):
        raise ValueError("Choose unique harnesses from react,direct")
    selected = profiles(cfg["models"], args.models or cfg["select"], args.live)
    exp.prepare()
    tasks = choose(
        json.loads((exp.PUBLIC / "beer_factory.json").read_text()),
        cfg["limit"] if args.limit is None else args.limit,
        cfg["seed"] if args.seed is None else args.seed,
        args.uuids,
    )
    mode = "live" if args.live else "smoke"
    jobs = list(product(tasks, selected, harnesses))
    plan = dict(
        mode=mode,
        dataset=exp.SPEC["dataset"],
        image=exp.image_tag(),
        harnesses=harnesses,
        uuids=[t["uuid"] for t in tasks],
        models={
            name: dict(
                id=p["model"],
                endpoint_hash=hashlib.sha256(p.get("url", "").encode()).hexdigest(),
            )
            for name, p in selected.items()
        },
    )
    print(
        f"{mode}: {len(jobs)} cases, {workers} workers, at most {len(jobs) * 5 if args.live else 0} provider requests",
        flush=True,
    )
    if args.plan:
        print(json.dumps(plan, indent=2))
        return True
    exp.execute("doctor", None)
    if args.resume:
        root = args.resume.resolve()
        if json.loads((root / "plan.json").read_text()) != plan:
            raise ValueError("Resume plan mismatch")
    else:
        root = (
            exp.ROOT
            / "runs"
            / (
                "batch-"
                + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                + "-"
                + secrets.token_hex(3)
            )
        )
        root.mkdir(parents=True)
        save(root / "plan.json", plan)
    print(f"Batch: {root}", flush=True)
    with (root / ".batch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return dispatch(root, mode, selected, jobs, workers, plan)


def dispatch(root, mode, selected, jobs, workers, plan):
    results = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = [
            pool.submit(case, root, mode, selected[m], m, h, t) for t, m, h in jobs
        ]
        try:
            for future in as_completed(pending):
                row = future.result()
                results.append(row)
                print(
                    f"[{len(results)}/{len(jobs)}] {row['profile']}/{row['harness']} {row['uuid']} {row['status']} {row['error']}",
                    flush=True,
                )
        except BaseException:
            for job in pending:
                job.cancel()
            raise
    return summarize(root, results, plan)


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(0 if main() else 1)
