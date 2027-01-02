"""Passive zone estimates and matching helpers. No device commands."""
from bisect import bisect_right
from math import ceil, floor, isfinite
from statistics import median

CURVE = ('curve_basepoint', 'curve_cutoff', 'feed_minimum', 'manual_adaptation',
         'override_setpoint', 'valve_scaling', 'dynamic_adaptation', 'fast_heatup', 'boost')


def curve(values):
    if len(values) != len(CURVE) or any(x != 'off' for x in values[4:]):
        return None
    try:
        nums = [float(x) for x in values[:4]]
    except (ValueError,TypeError):
        return None
    return nums if all(isfinite(x) for x in nums) and nums[0] < nums[1] else None


def label_history(rows, series):
    """Recover configuration for legacy samples using preceding recorder states."""
    times = [[t for t,_ in trace] for trace in series]
    out = []
    for row in rows:
        if 'curve' in row:
            out.append(row)
            continue
        indexes = [bisect_right(ts, row['sample_at'])-1 for ts in times]
        vals = [trace[i][1] if i >= 0 else None for trace,i in zip(series,indexes)]
        out.append(dict(row, curve=curve(vals)))
    return out


def match_local(zones, batteries, thermostats):
    # Link by registry device and serial only. Do not guess by friendly name.
    result = {}
    for zone, device in zones.items():
        serials = batteries.get(device, set()) if device else set()
        if serials and all(len(thermostats.get(s, [])) == 1 for s in serials):
            result[zone] = sorted(thermostats[s][0] for s in serials)
    return result


def consensus(rows):
    if not rows or any(not row or None in row or row[2] not in ('idle','heating')
                       or not 0 < row[0] < 50 or not 0 < row[1] < 50 for row in rows):
        return None
    temps, goals, actions = zip(*rows)
    if len(set(goals)) > 1 or len(set(actions)) > 1 or max(temps)-min(temps) > .5:
        return None
    return (round(median(temps),2), goals[0], actions[0])


def forecasts(zones, trends, watch, floor_c):
    result = {}
    for zone, row in zones.items():
        if not row or None in row or row[2] not in ('idle','heating'):
            continue
        actual, target, action = row
        trend = trends.get(zone, {})
        rate = trend.get('warming')
        gap = round(target-actual,2)
        usable = trend.get('warming_windows',0) >= 3 and rate is not None and rate > 0
        eta = 0 if gap <= .1 else None
        if gap > .1 and usable and action == 'heating':
            eta = ceil(gap/rate*4)*15
        high = trend.get('peak_goal')
        night = None
        if high is not None and usable:
            # At most two hours of recovery and never more than 2 K setback.
            night = ceil((high-min(2,2*rate))*2)/2
            if zone == watch:
                night = max(floor_c,night)
        result[zone] = dict(gap=gap, rate=rate, minutes=eta, night=night, high=high,
                            windows=trend.get('warming_windows',0))
    return result


def wind_groups(rows, west):
    """Median idle slopes for continuous, unlit west wind vs other night periods."""
    groups = {}
    for zone in sorted(west):
        anchor = prev = None
        rates = {'west':[], 'other':[]}
        for row in rows:
            point = (row.get('west_rooms') or {}).get(zone)
            t = row['sample_at']
            wind = row.get('wind')
            if not point or row.get('light') != 'night' or wind not in rates:
                anchor = None
                continue
            if not anchor or t-prev > 420 or t <= prev or anchor[2:] != (point[1],wind):
                anchor = (t,point[0],point[1],wind)
            elif t-anchor[0] >= 1770:
                rates[wind].append((point[0]-anchor[1])*3600/(t-anchor[0]))
                anchor = (t,point[0],point[1],wind)
            prev = t
        groups[zone] = {k:dict(n=len(v),rate=round(median(v),2) if v else None)
                        for k,v in rates.items()}
    return groups
