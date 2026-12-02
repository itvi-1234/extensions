"""Check the AWS operations watcher against a small model and extension."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import yaml

import watch_aws_operations as watch

CONFIG = {
    "repository": "aws/api-models-aws",
    "path": "models/demo/service.json",
    "serviceShape": "com.amazonaws.demo#Demo",
    "kind": "aws.demo",
}


def release(version: str, bucket: list[str], service: list[str]) -> dict:
    return {
        "metadata": {"version": version},
        "spec": {
            "fieldValues": [
                {"field": "interface.operations[].name", "targetKind": "aws.demo", "targetType": "bucket",
                 "values": bucket},
                {"field": "interface.operations[].role", "targetKind": "aws.demo", "targetType": "bucket",
                 "values": ["source", "destination"]},
                {"field": "interface.operations[].name", "targetKind": "aws.demo", "targetType": "service",
                 "values": service},
                {"field": "interface.operations[].name", "targetKind": "aws.other", "targetType": "bucket",
                 "values": ["NotOurs"]},
            ]
        },
    }


class WatchTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.extension = self.root / "catalog/aws/demo"
        self.models = self.root / "models"
        self.write(self.extension / "aws-model.yaml", yaml.safe_dump(CONFIG))
        self.model(["GetObject", "PutObject", "ListBuckets"])

    def write(self, path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def model(self, operations: list[str]) -> None:
        shapes = {"com.amazonaws.demo#Demo": {"operations": [{"target": f"com.amazonaws.demo#{name}"}
                                                              for name in operations]}}
        self.write(self.models / CONFIG["path"], json.dumps({"shapes": shapes}))

    def release(self, version: str, bucket: list[str], service: list[str]) -> None:
        self.write(self.extension / f"releases/{version}/runtimeconditions.extension.yaml",
                   yaml.safe_dump(release(version, bucket, service)))

    def compare(self) -> dict:
        return watch.compare(self.extension / "aws-model.yaml", self.models)

    def test_matching_lists_need_nothing(self) -> None:
        self.release("0.1.0", ["GetObject", "PutObject"], ["ListBuckets"])
        result = self.compare()
        self.assertEqual((result["added"], result["removed"]), ([], []))
        self.assertIn("Nothing to do", watch.summary(result))

    def test_added_and_removed_operations_are_listed(self) -> None:
        self.release("0.1.0", ["GetObject", "OldThing"], [])
        result = self.compare()
        self.assertEqual(result["added"], ["ListBuckets", "PutObject"])
        self.assertEqual(result["removed"], ["OldThing"])
        text = watch.summary(result)
        self.assertIn("- PutObject", text)
        self.assertIn("**AWS removed**", text)
        self.assertIn(result["fingerprint"], text)

    def test_the_newest_release_is_compared_by_version_number(self) -> None:
        self.release("0.9.0", ["GetObject"], [])
        self.release("0.10.0", ["GetObject", "PutObject"], ["ListBuckets"])
        result = self.compare()
        self.assertEqual(result["version"], "0.10.0")
        self.assertEqual(result["added"], [])

    def test_the_same_difference_keeps_its_fingerprint(self) -> None:
        self.release("0.1.0", ["GetObject"], [])
        first = self.compare()["fingerprint"]
        self.assertEqual(self.compare()["fingerprint"], first)
        self.model(["GetObject", "PutObject", "ListBuckets", "NewOne"])
        self.assertNotEqual(self.compare()["fingerprint"], first)


if __name__ == "__main__":
    unittest.main()
