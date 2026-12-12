import json
import unittest
from pathlib import Path

from src.packages.contracts import check

FIXTURES = Path(__file__).parent / "fixtures"


class ContractsTest(unittest.TestCase):
    def test_positive_and_negative_fixtures(self):
        valid = json.loads((FIXTURES / "scenario.json").read_text(encoding="utf-8"))
        invalid = json.loads((FIXTURES / "invalid_contracts.json").read_text(encoding="utf-8"))
        for example in valid["examples"]:
            with self.subTest(kind=example["type"], valid=True):
                check(example["type"], example["data"])
        for example in invalid:
            with self.subTest(kind=example["type"], valid=False), self.assertRaises(ValueError):
                check(example["type"], example["data"])
