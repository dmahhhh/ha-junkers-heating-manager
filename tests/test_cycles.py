import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "junkers_heating_manager"))
from cycles import summarize_day


def flames(*pairs):
    return [(t, "flame", v) for t, v in pairs]


class TestDaily(unittest.TestCase):
    def test_midnight_and_open_run(self):
        data = summarize_day(flames((-60, "on"), (60, "off"), (120, "on")), 0, 180)
        self.assertEqual(data["starts"], 1)
        self.assertEqual(data["runtime"], 2)
        self.assertIsNone(data["average"])

    def test_no_phantom_restart(self):
        changes = flames((0, "off"), (60, "on"), (90, "unavailable"),
                         (150, "on"), (180, "off"))
        data = summarize_day(changes, 0, 240)
        self.assertEqual(data["coverage"], 75)
        self.assertEqual(data["runtime"], 1)
        self.assertEqual(data["starts"], 1)
        self.assertEqual(data["completed"], 0)

    def test_mode_switch(self):
        events = flames((0, "off"), (60, "on"), (120, "on"), (240, "off"))
        events += [(0, "operation", "on"), (120, "hot_water", "off"),
                   (180, "hot_water", "on")]
        data = summarize_day(events, 0, 300)
        self.assertEqual([data[k] for k in ("heat", "water", "unclassified")], [1, 1, 1])
        self.assertEqual(data["short_runs"], 0)
        self.assertEqual(data["average"], 3)

    def test_short(self):
        events = flames((0, "off"), (60, "on"), (120, "off"), (150, "on"), (450, "off"))
        data = summarize_day(events, 0, 500)
        self.assertEqual(data["short_runs"], 1)
        self.assertEqual(data["average"], 3)
        self.assertEqual(data["last_run"], 5)

    def test_empty(self):
        data = summarize_day([], 0, 500)
        self.assertIsNone(data["runtime"])
        self.assertEqual(data["coverage"], 0)
