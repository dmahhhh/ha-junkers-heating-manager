import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "junkers_heating_manager"))
from observation import summarize


class TestObservation(unittest.TestCase):
    def test_partial(self):
        value, attrs = summarize({"a": "heating", "b": "idle", "c": None})
        self.assertEqual(value, 1)
        self.assertEqual(attrs["observed_count"], 2)
        self.assertEqual(attrs["unavailable_zones"], ["c"])

    def test_missing(self):
        self.assertIsNone(summarize({"a": None, "b": "unknown"})[0])

    def test_inactive(self):
        self.assertEqual(summarize({"a": "idle", "b": "off"})[0], 0)
