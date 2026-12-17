import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import batch
from tests.test_experiment import sample


class BatchTests(unittest.TestCase):
    def test_sample_is_paired_and_order_independent(self):
        rows = [{**sample(), "uuid": str(i)} for i in range(8)]
        self.assertEqual(
            batch.choose(rows, 4, 42, None), batch.choose(rows[::-1], 4, 42, None)
        )
        self.assertEqual(
            [t["uuid"] for t in batch.choose(rows, 1, 42, ["3", "0"])], ["3", "0"]
        )
        for ids in (["3", "3"], ["unknown"]):
            with self.assertRaises(ValueError):
                batch.choose(rows, 1, 42, ids)

    def test_profiles_use_different_envs_without_storing_keys(self):
        cfg = {
            "one": {"id": "m1", "base_url_env": "URL", "key_env": "A_API_KEY"},
            "two": {"id_env": "MODEL", "base_url_env": "URL", "key_env": "B_API_KEY"},
        }
        with patch.dict(
            os.environ,
            {
                "MODEL": "m2",
                "URL": "https://example.org",
                "A_API_KEY": "hidden1",
                "B_API_KEY": "hidden2",
            },
        ):
            selected = batch.profiles(cfg, ["one", "two"], True)
        self.assertEqual([s["model"] for s in selected.values()], ["m1", "m2"])
        self.assertNotIn("hidden", json.dumps(selected))

    def test_failed_case_retried_and_success_skipped(self):
        task = batch.exp.select([sample()])
        with tempfile.TemporaryDirectory() as tmp:
            args = (
                Path(tmp),
                "smoke",
                {"model": "mock-flash"},
                "flash",
                "direct",
                task,
            )

            def result(*args, out, **kw):
                turn = {
                    "query": "query",
                    "sequence": {"tool_call": [{"name": "get_first_brewed_brand"}]},
                    "answer": json.dumps({"brand_name": "demo"}),
                }
                data = {
                    "status": "success",
                    "duration_s": 1.0,
                    "output": [turn],
                    "uuid": task["uuid"],
                    "domain": "beer_factory",
                }
                for name in batch.exp.ARTIFACTS:
                    (out / name).write_text(
                        json.dumps([data] if name == "beer_factory.json" else {})
                    )

            with patch.object(batch.exp, "execute", side_effect=RuntimeError):
                self.assertEqual(batch.case(*args)["status"], "failed")
            with patch.object(batch.exp, "execute", side_effect=result) as run:
                row = batch.case(*args)
                self.assertEqual(row["status"], "passed")
                self.assertEqual(row, batch.case(*args))
                self.assertEqual(run.call_count, 1)
            self.assertEqual(len(list(Path(tmp).rglob("attempt-*"))), 2)
