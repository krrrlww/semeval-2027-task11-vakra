"""Offline checks. No Docker, external requests or benchmark scores."""

import logging
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
import yaml
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI

from harnesses import HARNESS
from scripts import common
from scripts.evaluate import pair
from scripts.run import Trace


class Experiment(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.c = common.config()
        self.c["dataset"].update(domains={}, subtasks=[1, 2, 3, 4], samples_per_subtask=1)
        self.enterContext(patch.object(common, "data", return_value=self.root))
        for st in range(1, 5):
            for domain in ["a", "b"]:
                turns = [{"query": "question", "turn_id": 1}]
                if st == 4:
                    turns.insert(0, dict(query="earlier", answer="old", turn_id=0))
                record = dict(uuid=f"{domain}-{st}", domain=domain, dialogue=dict(turns=turns))
                for side in ["input", "output"]:
                    common.write(common.folder(self.c, st) / side / f"{domain}.json", [record])

    def test_sampling_and_alignment(self):
        from benchmark.runner_helpers import BenchmarkResult, save_results_ground_truth

        tasks = common.select(self.c)
        self.c["models"] = ["another"]
        self.assertEqual(tasks, common.select(self.c))
        self.assertEqual([st for st, i in tasks], [1, 2, 3, 4])
        self.assertEqual(tasks[-1][1].context[1].content, "old")
        for st, item in tasks:
            dst = self.root / str(st)
            result = BenchmarkResult(
                item.uuid, item.domain, item.query, status="error", error="offline"
            )
            save_results_ground_truth([result], dst)
            selected = [dict(st=st, domain=item.domain, uuid=item.uuid)]
            pair(self.c, st, selected, dst, self.root)
            with self.assertRaises(ValueError):
                pair(self.c, st, selected * 2, dst, self.root)
            (dst / f"{item.domain}.json").write_text("[]")
            with self.assertRaises(ValueError):
                pair(self.c, st, selected, dst, self.root)

    def test_domains_and_limits(self):
        self.c["dataset"].update(domains={2: ["b"]}, subtasks=[2])
        self.assertEqual(common.select(self.c)[0][1].domain, "b")
        self.c["dataset"]["samples_per_subtask"] = 2
        with self.assertRaises(ValueError):
            common.select(self.c)

    def test_unavailable_harness(self):
        self.c["harnesses"] = ["penguin"]
        path = self.root / "config.yaml"
        path.write_text(yaml.safe_dump(self.c))
        with self.assertRaises(NotImplementedError):
            common.config(path)

    def test_clients_and_redaction(self):
        for provider in ["openai", "anthropic"]:
            with patch.dict(
                os.environ,
                dict(
                    X_PROVIDER=provider,
                    X_MODEL_ID="model",
                    X_BASE_URL="https://example.invalid",
                    X_API_KEY="test-secret",
                ),
            ):
                self.assertEqual(common.model("x").max_retries, 0)
                self.assertNotIn("test-secret", common.redact("failed test-secret"))


class ReAct(unittest.IsolatedAsyncioTestCase):
    async def test_official_agent_with_offline_transport(self):
        logging.disable(logging.WARNING)
        import benchmark_runner
        from evaluator import evaluator

        self.assertTrue(callable(evaluator.evaluate_capability))
        factory = HARNESS["react"]()
        self.assertIs(factory, benchmark_runner._get_agent)

        @tool
        def ping(value: str) -> str:
            """Echo the argument."""
            return value

        requests = []

        def respond(request):
            requests.append(request)
            msg = {"role": "assistant", "content": "done"}
            if len(requests) == 1:
                msg.update(
                    content=None,
                    tool_calls=[
                        dict(
                            id="1",
                            type="function",
                            function=dict(name="ping", arguments='{"value":"ok"}'),
                        )
                    ],
                )
            return httpx.Response(
                200,
                json=dict(
                    id="offline",
                    model="offline",
                    created=1,
                    object="chat.completion",
                    choices=[
                        dict(
                            index=0,
                            message=msg,
                            finish_reason="tool_calls" if len(requests) == 1 else "stop",
                        )
                    ],
                    usage=dict(prompt_tokens=2, completion_tokens=1, total_tokens=3),
                ),
            )

        trace = Trace(2)
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            llm = ChatOpenAI(
                api_key="offline",
                model="offline",
                http_async_client=client,
                max_retries=0,
                base_url="https://example.invalid",
            ).model_copy(update={"callbacks": [trace]})
            agent = factory(2, llm, [ping], max_iterations=3)
            result = await agent.run("ping")
            self.assertEqual(result.content, "done")
            self.assertEqual(result.tool_calls[0]["tool_name"], "ping")
            self.assertEqual(trace.calls[1]["usage"]["total_tokens"], 3)
            with self.assertRaisesRegex(RuntimeError, "call limit"):
                await agent.run("again")
            self.assertEqual(len(requests), 2)
