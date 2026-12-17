"""Prepare ST2 evaluator pairs after inference. Never runs inside Agent."""

import json
import sys
from pathlib import Path


def pair(run, reference):
    manifest = run / "manifest.json"
    if manifest.exists() and json.loads(manifest.read_text())["mode"] != "live":
        raise ValueError("Mock runs cannot be evaluated")
    name = "beer_factory.json"
    predictions = json.loads((run / name).read_text())
    ids = {item["uuid"] for item in predictions}
    if not predictions or len(ids) != len(predictions):
        raise ValueError("Missing or duplicate predictions")
    if manifest.exists():
        expected = json.loads(manifest.read_text()).get("uuids")
        if expected and ids != set(expected):
            raise ValueError("Incomplete batch; resume failed cases first")
    golds = [item for item in json.loads(reference.read_text()) if item["uuid"] in ids]
    by_id = {item["uuid"]: item for item in golds}
    if len(golds) != len(ids) or set(by_id) != ids:
        raise ValueError("Missing or duplicate references")
    for pred in predictions:
        gold = by_id[pred["uuid"]]
        if pred["status"] != "success" or pred["domain"] != "beer_factory":
            raise ValueError("Need successful beer_factory predictions")
        if (
            gold["domain"] != pred["domain"]
            or gold["output"][0]["query"] != pred["output"][0]["query"]
        ):
            raise ValueError("Mismatched reference")
    dst = run / "eval"
    dst.mkdir(mode=0o700)
    for folder, row in [("prediction", predictions), ("groundtruth", golds)]:
        (dst / folder).mkdir()
        (dst / folder / name).write_text(json.dumps(row, indent=2))


if __name__ == "__main__":
    pair(*map(Path, sys.argv[1:]))
