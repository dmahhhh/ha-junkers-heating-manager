"""Correlate changes on a common UTC timeline without interpolating readings."""
from collections import defaultdict
from itertools import groupby
from math import isfinite


def number(value):
    try:
        n = float(value)
    except (ValueError, TypeError):
        return None
    return n if isfinite(n) else None


def analyze(events, yesterday, today, end, max_step=0.10):
    """Use local day boundaries supplied as epoch seconds, plus a rolling hour."""
    hour = end - 3600
    state = {}
    totals = defaultdict(float)
    flags = defaultdict(int)
    valid = set()
    parts = defaultdict(float)
    pending = defaultdict(float)
    bands = defaultdict(lambda: [0, 0])
    pauses = []
    stopped = None
    previous = None
    last_change = None
    cursor = min(yesterday, hour)

    def advance(stop):
        nonlocal cursor
        flame = state.get("flame")
        known = flame in ("on", "off")
        elapsed = stop - cursor
        day_seconds = max(0, stop - max(cursor, today))
        hour_seconds = max(0, stop - max(cursor, hour))
        if known:
            totals["hour_seen"] += hour_seconds
            totals["seen"] += day_seconds
            temp = state.get("outside")
            if temp is not None and day_seconds:
                bands[int(temp // 5) * 5][0] += day_seconds
        elif elapsed:
            pending["gap"] += elapsed
        if flame == "on":
            totals["burn"] += day_seconds
            mode = "other"
            if state.get("hot_water") == "on":
                mode = "water"
            elif state.get("hot_water") == "off" and state.get("operation") == "on":
                mode = "heat"
            pending[mode] += elapsed
        cursor = stop

    def meter(at, value):
        nonlocal previous, last_change
        value = number(value)
        if value is not None and value < 0:
            value = None
        if previous is not None and value == previous[1]:
            return
        if previous is not None:
            for key, start, finish in periods:
                if previous[0] <= start and at >= finish:
                    valid.add(key)
        if value is None:
            if at >= today:
                flags["missing"] += 1
            previous = None
            pending.clear()
            return
        if previous is not None:
            since, old = previous
            change = round(value - old, 6)
            # Shadow check only. Never change accepted gas totals or allocate
            # an uncertain gap to a particular burner cycle.
            if since >= today and change > max_step:
                dt = at-since
                if 0 < dt <= 3600 and change <= 2.5*dt/3600 and not pending["gap"] and sum(
                        pending[k] for k in ("heat","water","other")) > 0:
                    flags["plausible"] += 1
                    totals["candidate"] += change
                else:
                    totals["rejected"] += change
            if 0 < change <= max_step:
                for key, start, finish in periods:
                    if start <= at < finish:
                        totals[key] += change
                        valid.add(key)
                if at >= today:
                    run = sum(pending[k] for k in ("heat", "water", "other"))
                    if since < today or at - since > 1200 or pending["gap"] or not run:
                        parts["uncertain"] += change
                    else:
                        for k in ("heat", "water", "other"):
                            parts[k] += change * pending[k] / run
            elif at >= today:
                flags["reset" if change < 0 else "jump"] += 1
        previous = (at, value)
        last_change = at
        pending.clear()

    periods = [("gas_today", today, end + 1), ("gas_yesterday", yesterday, today),
               ("gas_hour", hour, end + 1)]
    ordered = sorted(events, key=lambda e: e[0])
    for at, group in groupby(ordered, key=lambda e: e[0]):
        if at > end:
            break
        if at >= cursor:
            advance(at)
        old = state.get("flame")
        updates = {key: value for _, key, value in group}
        if "gas" in updates:
            meter(at, updates.pop("gas"))
        state.update(updates)
        new = state.get("flame")
        if new == old:
            continue
        if old == "off" and new == "on":
            if at >= hour:
                totals["hour_starts"] += 1
            if at >= today:
                if stopped is not None:
                    pauses.append(at - stopped)
                temp = state.get("outside")
                if temp is not None:
                    bands[int(temp // 5) * 5][1] += 1
                if state.get("hot_water") == "off" and state.get("operation") == "on":
                    if state.get("zones") is not None:
                        flags["assessed"] += 1
                        if state["zones"] == 0:
                            flags["no_demand"] += 1
                    else:
                        flags["unknown_demand"] += 1
        stopped = at if at >= today and old == "on" and new == "off" else None
    advance(end)
    if previous:
        for key, start, finish in periods:
            if previous[0] <= start and finish > start:
                valid.add(key)
    # A stable counter can mean either no use or no new reports.
    age = round((end - last_change) / 60, 1) if last_change is not None and previous else None
    result = {key: round(totals[key], 3) if key in valid else None for key, _, _ in periods}
    for key, amount in {
        "gas_heat": parts["heat"], "gas_water": parts["water"],
        "gas_other": parts["other"] + parts["uncertain"],
        "gas_linked": parts["heat"] + parts["water"] + parts["other"],
    }.items():
        result[key] = round(amount, 3) if "gas_today" in valid else None
    result.update({
        "meter_age": age,
        "anomalies": sum(flags[k] for k in ("jump", "reset", "missing")) if last_change is not None else None,
        "hour_starts": int(totals["hour_starts"]) if totals["hour_seen"] else None,
        "pause": round(sum(pauses) / len(pauses) / 60, 2) if pauses else None,
        "duty": round(100 * totals["burn"] / totals["seen"], 1) if totals["seen"] else None,
        "no_demand": flags["no_demand"] if flags["assessed"] else None,
        "details": {
            "no_demand": {"assessed": flags["assessed"], "unknown": flags["unknown_demand"]},
            "anomalies": dict(jump=flags["jump"],reset=flags["reset"],missing=flags["missing"],
                              plausible=flags["plausible"], candidate_m3=round(totals["candidate"],3),
                              rejected_m3=round(totals["rejected"],3),
                              simulated_m3=round(totals["gas_today"]+totals["candidate"],3)
                              if "gas_today" in valid else None),
            "hour_starts": {"coverage_percent": round(totals["hour_seen"] / 36, 1)},
            "pause": {"samples": len(pauses)},
            "duty": {"outside_bands": [
                {"from_c": low, "hours": round(seconds / 3600, 2), "starts": count,
                 "starts_per_hour": round(count * 3600 / seconds, 1)}
                for low, (seconds, count) in sorted(bands.items()) if seconds
            ]},
        },
    })
    return result
