"""Validate the run and give IBM's evaluator only the sampled reference rows."""

import fcntl
import json
import os
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.common import TRACKS, config, folder, judge_config, redact, revision, write


def pair(c, st, tasks, pred, gt):
    from evaluator.utils import pair_dialogues_by_uuid, read_domain_file
    from validate_output import validate_file

    domains = defaultdict(list)
    for row in tasks:
        if row["st"] == st:
            domains[row["domain"]].append(row["uuid"])
    if not domains or set(domains) != {p.stem for p in pred.glob("*.json")}:
        raise ValueError(f"ST{st}: prediction domains differ from tasks.json")
    for domain, ids in domains.items():
        path = pred / f"{domain}.json"
        errors = validate_file(path)
        if errors:
            raise ValueError(f"{path}: {errors[:3]}")
        gold = read_domain_file(folder(c, st) / "output" / path.name)
        wanted = set(ids)
        subset = [g for g in gold if g["uuid"] in wanted]
        predictions = read_domain_file(path)
        pairs, missing, extra = pair_dialogues_by_uuid(subset, predictions)
        if (
            missing
            or extra
            or not len(pairs) == len(ids) == len(subset) == len(predictions)
            or any(r["domain"] != domain for r in predictions)
        ):
            raise ValueError(f"{path}: missing, duplicate or extra UUIDs or wrong domain")
        (gt / path.name).write_text(json.dumps(subset))


def evaluate(job, opts, policy):
    from evaluator import evaluator as ibm

    st, dst, gt = job
    name = "capability_" + TRACKS[st]
    registry = {
        name: ibm.CapabilityPolicy(
            correctness_judge=ibm.CorrectnessJudge(config=opts),
            groundedness_judge=ibm.GroundednessJudge(config=opts, k=3),
            exactmatch_judge=ibm.ExactMatchJudge(config=opts),
        )
    }
    out = dst / "scores.json"
    results = ibm.evaluate_capability(
        name,
        gt,
        dst / "predictions",
        out,
        registry,
        mcp_config=ibm.select_evaluator_mcp_config(st),
        policy_judge_path=policy if st == 4 else None,
    )
    metrics = results["summary"]
    errors = json.loads(ibm.error_report_path(out).read_text())["summary"]
    issues = []
    if st == 4 and not policy:
        issues.append("ST4 missing official Policy Judge")
    if errors["unresolved_ground_truth_calls"] or errors["samples_with_llm_errors"]:
        issues.append("See IBM error report")
    if (
        metrics["n_domains"] != len(list(gt.glob("*.json")))
        or metrics["n_missing_predictions"]
        or metrics["n_extra_predictions"]
    ):
        issues.append("Incomplete domain coverage")
    return {"complete": not issues, "issues": issues, "ibm": metrics}


def main(root):
    c = config(root / "config.yaml")
    if json.loads((root / "versions.json").read_text())["ibm"] != revision():
        raise ValueError("IBM revision differs from the run")
    tasks = json.loads((root / "tasks.json").read_text())
    settings = config()["evaluation"]
    policy = settings["policy_judge"]
    if policy:
        policy = str(Path(policy).expanduser().resolve(strict=True))
    elif 4 in c["dataset"]["subtasks"]:
        print("ST4 缺少官方 Policy Judge，以下分数不完整。", flush=True)
    with TemporaryDirectory() as tmp:
        jobs = []
        for model in c["models"]:
            for harness in c["harnesses"]:
                for st in c["dataset"]["subtasks"]:
                    dst = root / model / harness / f"st{st}"
                    gt = Path(tmp) / str(len(jobs))
                    gt.mkdir()
                    pair(c, st, tasks, dst / "predictions", gt)
                    jobs.append((st, dst, gt))
        opts = judge_config({"evaluation": settings})
        info = dict(settings, model=opts["model_name"])
        metadata = root / "judge.json"
        if metadata.exists() and json.loads(metadata.read_text()) != info:
            raise ValueError(
                "Judge settings changed. Copy the run without scores and judge.json before re-evaluating."
            )
        write(metadata, info)
        print("调用 IBM Evaluator 和 Judge API，可能计费。", flush=True)
        summary = {}
        with ThreadPoolExecutor(max_workers=settings["concurrency"]) as pool:
            for job, result in zip(jobs, pool.map(lambda j: evaluate(j, opts, policy), jobs)):
                label = str(job[1].relative_to(root))
                summary[label] = result
                write(root / "scores_summary.json", summary)
                print(label, result["issues"] or result["ibm"]["mean_dialogue_score"])
        return all(s["complete"] for s in summary.values())


if __name__ == "__main__":
    os.umask(0o077)
    try:
        root = Path(os.environ["RUN"]).resolve()
        with (root / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            sys.exit(0 if main(root) else 1)
    except Exception as exc:
        sys.exit(redact(f"{type(exc).__name__}: {exc}"))
