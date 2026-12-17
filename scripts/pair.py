"""Prepare a single ST2 evaluator pair after inference. Never runs inside Agent."""

import json
import sys
from pathlib import Path


def pair(run, reference):
    manifest = run / "manifest.json"
    if manifest.exists() and json.loads(manifest.read_text())["mode"] != "live":
        raise ValueError("Mock runs cannot be evaluated")
    name = "beer_factory.json"
    (pred,) = json.loads((run / name).read_text())
    if pred["status"] != "success" or pred["domain"] != "beer_factory":
        raise ValueError("Need a successful beer_factory prediction")
    (gold,) = [
        item
        for item in json.loads(reference.read_text())
        if item["uuid"] == pred["uuid"]
    ]
    if (
        gold["domain"] != pred["domain"]
        or gold["output"][0]["query"] != pred["output"][0]["query"]
    ):
        raise ValueError("Mismatched reference")
    dst = run / "eval"
    dst.mkdir(mode=0o700)
    for folder, row in [("prediction", pred), ("groundtruth", gold)]:
        (dst / folder).mkdir()
        (dst / folder / name).write_text(json.dumps([row], indent=2))


if __name__ == "__main__":
    pair(*map(Path, sys.argv[1:]))
