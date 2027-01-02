"""Read-only comparison against the real heating target. All temperatures in °C."""
from math import isfinite
from statistics import mean, median


def sunlight(azimuth, elevation, direct):
    """Classify a forecast proxy, never a measured gain through a window."""
    if elevation is None:
        return "no_data"
    if elevation < 0:
        return "night"
    if azimuth is None:
        return "no_data"
    if not 210 <= azimuth <= 330 or elevation < 3:
        return "day"
    if direct is None:
        return "possible"
    return "west" if direct >= 20 else "weak"


def propose(boiler, rooms, priority, trends):
    """Bound a hypothetical room correction around the current controller target."""
    if boiler.get("hot_water") == "on":
        return {"reason": "water"}
    if boiler.get("operation") == "off":
        return {"reason": "off"}
    if boiler.get("error") not in ("0", "0.0"):
        return {"reason": "fault" if boiler.get("error") else "missing"}
    if boiler.get("operation") != "on" or boiler.get("hot_water") != "off":
        return {"reason": "missing"}
    values = [boiler.get(k) for k in ("target", "feed", "outside", "maximum")]
    if any(v is None or not isfinite(v) for v in values):
        return {"reason": "missing"}
    target, feed, outside, maximum = values
    if not (20 <= target <= maximum <= 95 and 0 < feed <= 100 and -45 <= outside <= 50):
        return {"reason": "range"}
    if not rooms or any(v is None for v in rooms.values()) or not set(priority) <= rooms.keys():
        return {"reason": "zones"}
    calls = {}
    for zone, (actual, wanted, mode) in rooms.items():
        if mode == "off":
            continue
        if mode not in ("heating", "idle") or actual is None or wanted is None:
            return {"reason": "zones"}
        if not (0 < actual < 50 and 0 < wanted < 50):
            return {"reason": "zones"}
        if mode == "heating":
            calls[zone] = round(max(0, wanted - actual), 2)
    if not calls:
        return {"reason": "idle"}
    def weight(z):
        if priority and z not in priority:
            return .6
        trend = trends.get(z, {})
        rate = trend.get("warming")
        if trend.get("warming_windows",0) >= 3 and rate is not None and rate < .5:
            return 1.2
        return 1
    weights = {z: gap * weight(z) for z, gap in calls.items()}
    driver = max(weights, key=weights.get)
    gap = weights[driver]
    learned = trends.get(driver, {})
    rate = learned.get("warming")
    slow = learned.get("warming_windows", 0) >= 5 and rate is not None and rate < 0.4
    if gap >= 0.3:
        offset = min(2, 0.5 * int(gap / 0.3 + 1e-6) + (0.5 if slow else 0))
    elif max(calls.values()) <= 0.1 and len(calls) <= len(rooms) / 3:
        offset = -1 if outside > 0 else -0.5
    else:
        offset = 0
    candidate = round(min(maximum, max(20, target + offset)), 2)
    delta = round(candidate - target, 2)
    reason = "raise" if delta > 0 else "lower" if delta < 0 else "hold"
    if candidate < target + offset:
        reason = "limit"
    return {"reason": reason, "sim_c": candidate, "target_c": target, "feed_c": feed,
            "delta_k": delta, "outside_c": outside, "calls": len(calls),
            "driver": driver, "gap_k": calls[driver], "slow_bonus": slow and gap >= 0.3}


def compare(rows, now, west):
    """One equally weighted snapshot per five-minute UTC slot. Never fill gaps."""
    by_slot = {}
    for row in rows:
        t = row.get("sample_at")
        if isinstance(t, (int, float)) and now - 72 * 3600 < t <= now:
            by_slot[int(t // 300)] = row
    snapshots = [by_slot[k] for k in sorted(by_slot)]
    report = {}
    keys = ("target_c", "feed_c", "sim_c", "delta_k")
    for hours in (24, 48, 72):
        valid = [s for s in snapshots if s["sample_at"] > now - hours * 3600
                 and all(s.get(k) is not None for k in keys)]
        stats = {k: round(mean(s[k] for s in valid), 2) if valid else None for k in keys}
        stats["samples"] = len(valid)
        stats["lower"] = sum(s["delta_k"] < 0 for s in valid)
        stats["higher"] = sum(s["delta_k"] > 0 for s in valid)
        report[str(hours)] = stats

    # Compare idle windows under the same exposure, not solar-adjusted setpoints.
    solar = {}
    for zone in west:
        values = {"west": [], "night": []}
        anchor = previous = None
        for row in snapshots:
            point = row.get("west_rooms", {}).get(zone)
            exposure = row.get("light")
            t = row["sample_at"]
            if not point or exposure not in values:
                anchor = previous = None
                continue
            actual, target = point
            if (anchor is None or t - previous > 450 or exposure != anchor[2]
                    or target != anchor[3]):
                anchor = (t, actual, exposure, target)
            elif t - anchor[0] >= 1800:
                values[exposure].append((actual - anchor[1]) * 3600 / (t - anchor[0]))
                anchor = (t, actual, exposure, target)
            previous = t
        solar[zone] = {k: {"windows": len(v), "rate": round(median(v), 2) if v else None}
                       for k, v in values.items()}
    return {"periods": report, "solar": solar, "recorded_slots": len(snapshots)}
