import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "junkers_heating_manager"))
from insights import analyze


def run(events, end=3600):
    return analyze(events, -86400, 0, end)


class InsightsTest(unittest.TestCase):
    def test_split_and_gas_balance(self):
        data = run([(0, "flame", "off"), (1, "gas", 50), (20, "flame", "on"),
                    (20, "hot_water", "off"), (20, "operation", "on"),
                    (60, "hot_water", "on"), (80, "flame", "off"), (100, "gas", 50.06)])
        self.assertEqual((data["gas_heat"], data["gas_water"], data["gas_linked"]),
                         (0.04, 0.02, 0.06))
        self.assertEqual(data["gas_hour"], data["gas_today"])
        self.assertEqual(data["gas_other"], 0)

    def test_replaced_meter_and_calibration(self):
        data = run([(1, "gas", 9000), (2, "gas", 100), (3, "gas", 100.10),
                    (4, "gas", 100.31), (5, "gas", 100.35)])
        self.assertEqual(data["anomalies"], 2)
        self.assertEqual(data["gas_today"], 0.14)
        self.assertEqual(data["gas_other"], 0.14)

    def test_gap_and_long_interval(self):
        data = run([(0, "flame", "on"), (1, "gas", 10), (5, "flame", "unknown"),
                    (6, "flame", "on"), (10, "gas", 10.02), (1300, "gas", 10.08)])
        self.assertEqual(data["gas_linked"], 0)
        self.assertEqual(data["gas_other"], 0.08)
        self.assertEqual(data["hour_starts"], 0)

    def test_unknown_is_not_idle(self):
        data = run([(0, "flame", "off"), (20, "flame", "on"),
                    (20, "operation", "on"), (20, "hot_water", "off")])
        self.assertIsNone(data["no_demand"])
        self.assertIsNone(data["gas_today"])
        self.assertIsNone(data["pause"])

    def test_known_starts_and_complete_pauses(self):
        data = run([(0, "flame", "off"), (0, "zones", 0), (0, "outside", -2),
                    (0, "operation", "on"), (0, "hot_water", "off"), (10, "flame", "on"),
                    (40, "flame", "off"), (100, "flame", "on"), (100, "hot_water", "on"),
                    (130, "flame", "off")], 180)
        self.assertEqual(data["pause"], 1)
        self.assertEqual(data["no_demand"], 1)
        self.assertEqual(data["duty"], 33.3)
        self.assertEqual(data["details"]["duty"]["outside_bands"][0]["from_c"], -5)

    def test_midnight_and_rolling_window(self):
        data = run([(-90000, "gas", 10), (-45, "gas", 10.02), (15, "gas", 10.05),
                    (-300, "flame", "off"), (-60, "flame", "on")], 180)
        self.assertEqual(data["gas_yesterday"], 0.02)
        self.assertEqual(data["gas_today"], 0.03)
        self.assertEqual(data["gas_hour"], 0.05)
        self.assertEqual(data["gas_other"], 0.03)
        self.assertEqual(data["hour_starts"], 1)

    def test_missing_meter_is_not_zero(self):
        data = run([(2, "gas", None), (6, "gas", "nan"), (8, "gas", "10")])
        self.assertIsNone(data["gas_today"])
        self.assertEqual(data["anomalies"], 2)
        self.assertIsNone(data["duty"])

    def test_still_meter(self):
        data = run([(-88000, "gas", 40), (200, "gas", 40)])
        self.assertEqual(data["gas_yesterday"], 0)
        self.assertEqual(data["gas_today"], 0)
        self.assertGreater(data["meter_age"], 1000)
