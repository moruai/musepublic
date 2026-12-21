"""Index alert gate (Modestas 2026-12-21): USTEC (NQ) and US500 (ES) alerts
only after price exits the night range 01:00-09:00 Europe/Vilnius. Until then
it is internal range, no alerts. Exit = wick beyond either side after 09:00.
Usage: index_gate.py SYMBOL [--status]. Exit 0 = open, 1 = closed.
"""
import json, sys, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo('Europe/Vilnius')


def status(sym):
    now = datetime.now(TZ)
    if now.hour < 9:
        return False, f'before 09:00 ({now:%H:%M})'
    url = f'https://biquote.io/api/{sym}/ohlc?interval=5m&limit=288'
    with urllib.request.urlopen(url, timeout=20) as r:
        data = json.load(r)
    bars = []
    for b in reversed(data['bars']):
        t = datetime.fromisoformat(b['openTime'].replace('Z', '+00:00')).astimezone(TZ)
        if t.date() == now.date():
            bars.append((t, b))
    rng = [b for t, b in bars if 1 <= t.hour < 9]
    if not rng:
        return False, 'no night range bars today'
    hi = max(b['high'] for b in rng)
    lo = min(b['low'] for b in rng)
    for t, b in bars:
        if t.hour >= 9 and (b['high'] > hi or b['low'] < lo):
            side = 'above' if b['high'] > hi else 'below'
            return True, f'night range {lo:.2f}-{hi:.2f}, exited {side} at {t:%H:%M}'
    return False, f'night range {lo:.2f}-{hi:.2f}, not exited yet (internal)'


if __name__ == '__main__':
    sym = sys.argv[1]
    try:
        open_, why = status(sym)
    except Exception as e:
        open_, why = True, f'gate check failed ({e}), fail-open'
    if '--status' in sys.argv:
        print(sym, ('OPEN ' if open_ else 'CLOSED ') + why)
    sys.exit(0 if open_ else 1)
