"""Passive bounded flow and group-demand experiments. No actuator interfaces."""
from statistics import mean

STEP = .5
DURATION = 15 * 60


def trial(sample, rooms, trends, learning, history, maximum, watch, enabled=True):
    """Use only data available at the time of this decision."""
    t = sample['sample_at']
    out = {'time': t, 'profile': sample.get('curve'), 'status': 'observe'}
    if not enabled:
        return out
    if sample.get('target_c') is None or not sample.get('curve') or not maximum:
        out['status'] = sample.get('reason') if sample.get('target_c') is None else 'profile'
        return out
    base = sample['target_c']
    active = sorted(k for k,v in rooms.items() if v and v[2]=='heating')
    if not active or not 20 <= base <= maximum:
        out['status'] = 'idle'
        return out
    out.update(status='training', target=base, feed=sample['feed_c'], active=active,
               actual=len(active), extra=[], complete=not sample.get('incomplete'))
    last = history[-1].get('trial', {}) if history else {}
    if (last.get('profile') != out['profile'] or not 0 <= t-last.get('time',0) <= 420
            or 'active' not in last):
        last = {}

    # Grouping is evaluated independently of the flow correction.
    scores = {}
    if out['complete'] and sample.get('light') not in ('west','possible'):
        for zone, row in rooms.items():
            if not row or zone == watch or row[2] != 'idle':
                continue
            actual, target, _ = row
            if actual is None or target is None or target < 16 or actual > target:
                continue
            gap = round(target-actual,2)
            tr = trends.get(zone,{})
            cooling = tr.get('idle') if tr.get('idle_windows',0) >= 3 else None
            expected = gap + min(.5, max(0,-(cooling or 0))*.25)
            if expected >= .1:
                scores[zone] = expected
    start = last.get('start')
    if start is not None and 0 <= t-start < DURATION:
        extra = [k for k in last.get('extra',[]) if k in scores]
    elif scores and (start is None or t-start >= 2*DURATION):
        extra = sorted(scores, key=lambda k:(-scores[k],k))[:2]
        start = t
    else:
        extra = []
    out.update(start=start, extra=extra, grouped=len(active)+len(extra))

    desired = learning.get('delta')
    if learning.get('state') != 'ready' or desired is None:
        return out
    # Limit the adjustment relative to the live weather curve, not the curve itself.
    previous = last.get('offset',0)
    changed = last.get('changed')
    desired = max(-1, min(1,desired))
    offset = previous
    if changed is None or t-changed >= DURATION:
        offset += max(-STEP,min(STEP,desired-previous))
    if (not out['complete'] or any(
            v and v[2]=='heating' and v[1]-v[0] > .2 for v in rooms.values())):
        offset = max(0,offset)
    if desired == 0 or offset*desired < 0:
        offset = 0
    candidate = min(maximum,max(20,base+offset))
    offset = round(candidate-base,2)
    if offset != previous:
        changed = t
    out.update(status='ready', limited=candidate, offset=offset, changed=changed,
               learned=learning['recommendation'])
    return out


def summary(rows, now, profile):
    """Pair measurements in five-minute slots. Never extrapolate savings."""
    slots = {}
    for row in rows:
        rec = row.get('trial')
        if rec and now-48*3600 < rec['time'] <= now:
            slots[int(rec['time']//300)] = rec
    seq = [slots[k] for k in sorted(slots)]
    same = [r for r in seq if profile and r['profile']==profile]
    pairs = [r for r in same if r.get('limited') is not None]
    groups = [r for r in same if r.get('complete')]
    starts = [r for r in groups if r['extra'] and r['start']==r['time']]
    checked = hits = 0
    for start in starts:
        left = start['time']
        future = []
        prev = left
        for r in seq:
            if r['time'] <= left:
                continue
            if (r['time']-prev > 420 or r['time']-left > DURATION+60 or
                    r['profile'] != profile or not r.get('complete')):
                break
            future.append(r)
            prev = r['time']
        if not future or prev-left < DURATION-60 or len(future) < 3:
            continue
        for zone in start['extra']:
            checked += 1
            hits += int(any(zone in r['active'] for r in future))

    def avg(records, key):
        return round(mean(r[key] for r in records),2) if records else None

    return dict(samples=len(pairs), profile=profile, slots=len(seq),
                first=seq[0]['time'] if seq else None,
                target=avg(pairs,'target'), feed=avg(pairs,'feed'),
                limited=avg(pairs,'limited'), learned=avg(pairs,'learned'),
                offset=avg(pairs,'offset'),
                higher=sum(r['offset']>0 for r in pairs),
                lower=sum(r['offset']<0 for r in pairs),
                phases=len(starts), group_samples=len(groups),
                actual=avg(groups,'actual'), grouped=avg(groups,'grouped'),
                checked=checked, hits=hits,
                recent=[dict(time=r['time'], extra=r['extra'], actual=r['actual']) for r in starts[-4:]])
