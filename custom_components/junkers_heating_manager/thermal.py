"""Descriptive room trends from non-overlapping intervals of Tado reports."""
from math import isfinite
from statistics import median

MAX_GAP = 45 * 60
MIN_WINDOW = 30 * 60
MIN_DEFICIT = 0.3


def room_trends(samples, start, end):
    """Samples are UTC seconds, actual °C, target °C and HVAC action."""
    rates = {"warming": [], "idle": []}
    durations = {"warming": 0, "idle": 0}
    temperatures = []
    observed = 0
    previous = None
    anchor = None
    size = 0
    for at, actual, target, action in sorted(samples, key=lambda row: row[0]):
        if not start <= at <= end:
            continue
        if (action not in ("heating", "idle", "off") or actual is None
                or not isfinite(actual) or (action == "heating" and
                (target is None or not isfinite(target)))):
            previous = anchor = None
            continue
        if previous is not None and at == previous:
            continue
        temperatures.append(actual)
        if previous is None or at - previous > MAX_GAP:
            anchor = None
        else:
            observed += at - previous
        previous = at
        mode = "warming" if action == "heating" else "idle"
        if anchor and (anchor[2] != target or anchor[3] != action):
            anchor = None
        if anchor is None:
            # Holding a setpoint is not a cold start.
            if mode == "warming" and target - actual < MIN_DEFICIT - 1e-6:
                continue
            anchor = (at, actual, target, action)
            size = 1
            continue
        size += 1
        elapsed = at - anchor[0]
        if elapsed < MIN_WINDOW or size < 3:
            continue
        rates[mode].append((actual - anchor[1]) * 3600 / elapsed)
        durations[mode] += elapsed
        anchor = None
        if mode == "idle" or target - actual >= MIN_DEFICIT - 1e-6:
            anchor = (at, actual, target, action)
            size = 1

    result = {
        "samples": len(temperatures),
        "observed_hours": round(observed / 3600, 1),
        "minimum_c": min(temperatures, default=None),
        "maximum_c": max(temperatures, default=None),
    }
    for key, values in rates.items():
        result[key] = round(median(values), 2) if values else None
        result[key + "_windows"] = len(values)
        result[key + "_hours"] = round(durations[key] / 3600, 2)
    return result
