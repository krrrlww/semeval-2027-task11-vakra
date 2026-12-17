import json
import tempfile
import unittest
from pathlib import Path

from scripts.pair import pair


class PairingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.run_dir = Path(temp.name)
        self.reference = self.run_dir / "reference.json"
        self.row = {
            "uuid": "a",
            "domain": "beer_factory",
            "output": [{"query": "example"}],
        }
        (self.run_dir / "beer_factory.json").write_text(
            json.dumps([{**self.row, "status": "success"}])
        )

    def test_pair_filters_other_ids(self):
        self.reference.write_text(json.dumps([{**self.row, "uuid": "b"}, self.row]))
        pair(self.run_dir, self.reference)
        subset = self.run_dir / "eval/groundtruth/beer_factory.json"
        self.assertEqual(json.loads(subset.read_text()), [self.row])

    def test_batch_requires_complete_predictions(self):
        manifest = {"mode": "live", "uuids": ["a", "b"]}
        (self.run_dir / "manifest.json").write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            pair(self.run_dir, self.reference)
        other = {**self.row, "uuid": "b"}
        self.reference.write_text(json.dumps([other, self.row]))
        predictions = [{**r, "status": "success"} for r in (self.row, other)]
        (self.run_dir / "beer_factory.json").write_text(json.dumps(predictions))
        pair(self.run_dir, self.reference)
        rows = json.loads(
            (self.run_dir / "eval/groundtruth/beer_factory.json").read_text()
        )
        self.assertEqual({row["uuid"] for row in rows}, {"a", "b"})

    def test_reject_mock(self):
        (self.run_dir / "manifest.json").write_text('{"mode":"smoke"}')
        with self.assertRaisesRegex(ValueError, "Mock"):
            pair(self.run_dir, self.reference)

    def test_reject_ambiguous_reference(self):
        for refs in ([], [self.row, self.row], [{**self.row, "domain": "other"}]):
            self.reference.write_text(json.dumps(refs))
            with self.assertRaises(ValueError):
                pair(self.run_dir, self.reference)
            self.assertFalse((self.run_dir / "eval").exists())
