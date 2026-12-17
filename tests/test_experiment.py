import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from infra.compat import adapt
from infra.gateway import mock, target
from scripts import experiment as exp


def sample():
    return {
        "uuid": exp.SPEC["uuid"],
        "domain": exp.SPEC["domain"],
        "num_turns": 1,
        "dialogue": {
            "turns": [{"query": "query", "turn_id": 0, "answer": "forbidden"}]
        },
        "ground_truth": "forbidden",
        "output": "forbidden",
    }


class IsolationTests(unittest.TestCase):
    def test_only_question_fields_cross_boundary(self):
        self.assertNotIn("forbidden", json.dumps(exp.select([sample()])))

    def test_duplicate_or_missing_task_fails(self):
        for rows in ([], [sample(), sample()]):
            with self.assertRaises(ValueError):
                exp.select(rows)

    def test_modified_cache_fails_closed(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(exp, "PUBLIC", Path(folder)),
        ):
            (exp.PUBLIC / "beer_factory.json").write_text("tampered")
            with self.assertRaisesRegex(ValueError, "SHA256"):
                exp.prepare()

    def test_no_provider_credentials_in_url(self):
        for url in (
            "http://host",
            "https://user:secret@host",
            "https://host?key=x",
            "https://host/v1/chat/completions",
        ):
            with self.assertRaises(ValueError):
                target(url)
        self.assertEqual(target("https://example.org/v1").path, "/v1")

    def test_live_requires_explicit_configuration(self):
        with (
            patch.dict("os.environ", {}, clear=True),
            patch.object(exp, "check_source"),
        ):
            with self.assertRaisesRegex(ValueError, "DEEPSEEK_API_KEY"):
                exp.run("live")

    def test_mock_echoes_tool_result_only(self):
        result = mock({"messages": [{"role": "tool", "content": "sample-observation"}]})
        self.assertEqual(
            result["choices"][0]["message"]["content"], "sample-observation"
        )

    def test_reject_unknown_files(self):
        with self.assertRaises(ValueError):
            exp.verify({"../data": "bad"}, sample(), False)

    def test_invalid_result_is_not_success(self):
        task = exp.select([sample()])
        files = {name: "{}" for name in exp.ARTIFACTS}
        record = {
            "uuid": task["uuid"],
            "domain": task["domain"],
            "status": "success",
            "output": [
                {
                    "query": "query",
                    "answer": "ok",
                    "sequence": {"tool_call": [{"name": "example"}]},
                }
            ],
        }
        files["beer_factory.json"] = json.dumps([record])
        exp.verify(files, task, False)
        for key, value in (
            ("status", "error"),
            ("uuid", "different"),
            ("domain", "other"),
        ):
            files["beer_factory.json"] = json.dumps([{**record, key: value}])
            with self.assertRaises(ValueError):
                exp.verify(files, task, False)

    def test_pinned_source_adaptations(self):
        exp.check_source()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in (
                "agents/components/tool_shortlister.py",
                "benchmark_runner.py",
            ):
                (root / name).parent.mkdir(exist_ok=True, parents=True)
                shutil.copy(exp.ROOT / "vakra" / name, root / name)
            adapt(root)
            for path in root.rglob("*.py"):
                compile(path.read_text(), str(path), "exec")
            with self.assertRaises(RuntimeError):
                adapt(root)
