import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "junkers_heating_manager"))
from simulation import compare, propose, sunlight


class SimulationTest(unittest.TestCase):
    def setUp(self):
        self.boiler = dict(feed=33, target=35, maximum=50, outside=5,
                           operation="on", hot_water="off", error="0")
        self.zones = {"a": (19.7, 20, "heating"), "b": (19.6, 20, "heating"),
                      "c": (21, 20, "idle")}

    def run_model(self, **changes):
        return propose({**self.boiler, **changes}, self.zones, {"a"}, {})

    def test_priority_and_slow_warming(self):
        self.assertEqual(self.run_model()["driver"], "a")
        for count, value in [(4, 35.5), (5, 36)]:
            trends = {"a": {"warming_windows": count, "warming": 0.2}}
            self.assertEqual(propose(self.boiler, self.zones, {"a"}, trends)["sim_c"], value)

    def test_reject_incomplete_or_inactive(self):
        for changes in (dict(hot_water="on"), dict(operation="off"), dict(error="2"),
                        dict(error=None), dict(outside=None), dict(feed=float("nan")),
                        dict(target=0), dict(maximum=32), dict(hot_water=None)):
            self.assertNotIn("sim_c", self.run_model(**changes))
        self.zones["a"] = None
        self.assertEqual(self.run_model()["reason"], "zones")

    def test_ceiling(self):
        self.zones["a"] = (17, 22, "heating")
        self.assertEqual(self.run_model()["delta_k"], 2)
        self.assertEqual(self.run_model(maximum=35.1)["sim_c"], 35.1)
        self.assertEqual(self.run_model(maximum=35)["reason"], "limit")

    def test_low_demand_and_idle(self):
        self.zones["a"] = (20, 20, "heating")
        self.zones["b"] = (20, 20, "idle")
        self.assertEqual(self.run_model()["delta_k"], -1)
        self.assertEqual(self.run_model(outside=-5)["delta_k"], -0.5)
        self.zones["a"] = (20, 20, "idle")
        self.assertEqual(self.run_model(), {"reason": "idle"})

    def test_sun_and_forecast(self):
        self.assertEqual(sunlight(240, 15, 25), "west")
        self.assertEqual(sunlight(240, 15, 2), "weak")
        self.assertEqual(sunlight(240, 15, None), "possible")
        self.assertEqual(sunlight(90, 20, 100), "day")
        self.assertEqual(sunlight(None, -5, None), "night")
        self.assertEqual(sunlight(None, None, None), "no_data")

    def test_comparison_excludes_pauses_and_deduplicates(self):
        now = 300000
        rows = [dict(self.run_model(), sample_at=now - age)
                for age in [0, 3600, 3599, 90000, 185000, 260000]]
        rows.append({"sample_at": now - 900, "reason": "water"})
        stats = compare(rows, now, [])["periods"]
        self.assertEqual([stats[k]["samples"] for k in ("24", "48", "72")], [2, 3, 4])
        self.assertEqual(stats["72"]["delta_k"], 0.5)
        self.assertEqual(stats["72"]["higher"], 4)
        self.assertIsNone(compare([], now, [])["periods"]["72"]["sim_c"])

    def test_west_vs_night_no_mixed_or_missing_intervals(self):
        rows = [{"sample_at": i * 300, "light": "west" if i < 7 else "night",
                 "west_rooms": {"a": [20 + i / 10, 18]}} for i in range(14)]
        solar = compare(rows, 4000, ["a"])["solar"]["a"]
        self.assertEqual(solar["west"], {"windows": 1, "rate": 1.2})
        self.assertEqual(solar["night"]["windows"], 1)
        rows.pop(3)
        rows[-1]["west_rooms"] = {}
        solar = compare(rows, 4000, ["a"])["solar"]["a"]
        self.assertIsNone(solar["west"]["rate"])
        self.assertIsNone(solar["night"]["rate"])
