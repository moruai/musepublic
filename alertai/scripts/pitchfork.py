"""Schiff pitchfork touch monitor: XAUUSD H1 and H4 (test).

Anchors = last three alternating confirmed swings (2 candles each side).
Schiff median line starts halfway between anchor A and the midpoint of B-C;
outer lines are parallels through B and C; 50% lines sit between median and
outers. Alert when a closed candle's range touches a line.
State in ~/hooks/state/pitchfork.json, journal pitchfork-journal.csv.
"""
import json, os, urllib.request
from datetime import datetime, timezone

SYMBOLS = ['XAUUSD']
TIMEFRAMES = {'h1': '1h', 'h4': '4h'}
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'pitchfork.json')
JOURNAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'pitchfork-journal.csv')


def fetch(sym, interval, limit=200):
    url = f'https://biquote.io/api/{sym}/ohlc?interval={interval}&limit={limit}'
    with urllib.request.urlopen(url, timeout=20) as r:
        data = json.load(r)
    return [b for b in reversed(data['bars']) if not b.get('isOpen')]


def swings(bars):
    out = []
    for i in range(2, len(bars) - 2):
        if bars[i]['high'] > max(bars[j]['high'] for j in (i-2, i-1, i+1, i+2)):
            out.append((i, 'H', bars[i]['high']))
        if bars[i]['low'] < min(bars[j]['low'] for j in (i-2, i-1, i+1, i+2)):
            out.append((i, 'L', bars[i]['low']))
    # keep alternating, most extreme of same-kind runs
    alt = []
    for s in out:
        if alt and alt[-1][1] == s[1]:
            better = s[2] > alt[-1][2] if s[1] == 'H' else s[2] < alt[-1][2]
            if better:
                alt[-1] = s
        else:
            alt.append(s)
    return alt


def pitchfork_lines(a, b, c):
    mx, my = (b[0] + c[0]) / 2, (b[2] + c[2]) / 2
    sx, sy = (a[0] + mx) / 2, (a[2] + my) / 2  # Schiff origin
    slope = (my - sy) / (mx - sx) if mx != sx else 0
    def line(x0, y0):
        return lambda x: y0 + slope * (x - x0)
    median = line(sx, sy)
    upper = line(b[0], b[2]) if b[1] == 'H' else line(c[0], c[2])
    lower = line(c[0], c[2]) if b[1] == 'H' else line(b[0], b[2])
    return {
        'median': median,
        'upper': upper,
        'lower': lower,
        'upper_50': lambda x: (median(x) + upper(x)) / 2,
        'lower_50': lambda x: (median(x) + lower(x)) / 2,
    }


def check(sym, tf, interval):
    bars = fetch(sym, interval)
    sw = swings(bars)
    if len(sw) < 3:
        return [], None
    a, b, c = sw[-3], sw[-2], sw[-1]
    lines = pitchfork_lines(a, b, c)
    x = len(bars) - 1
    last = bars[-1]
    anchor_key = f"{a[0]}:{a[2]}|{b[0]}:{b[2]}|{c[0]}:{c[2]}"
    events = []
    for name, fn in lines.items():
        level = fn(x)
        if last['low'] <= level <= last['high']:
            events.append({'symbol': sym, 'tf': tf, 'candle': last['openTime'],
                           'line': name, 'level': round(level, 3),
                           'close': last['close'],
                           'side': 'above' if last['close'] > level else 'below',
                           'anchors': anchor_key})
    info = {'anchors': [(s[1], s[2], bars[s[0]]['openTime']) for s in (a, b, c)],
            'levels_now': {k: round(fn(x), 2) for k, fn in lines.items()},
            'price': last['close']}
    return events, info


def main():
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    try:
        seen = set(json.load(open(STATE)))
    except Exception:
        seen = set()
    fresh, status = [], {}
    for sym in SYMBOLS:
        for tf, interval in TIMEFRAMES.items():
            try:
                events, info = check(sym, tf, interval)
                status[f'{sym} {tf}'] = info
                for e in events:
                    key = f"{e['symbol']}|{e['tf']}|{e['anchors']}|{e['line']}|{e['candle']}"
                    if key not in seen:
                        seen.add(key)
                        fresh.append(e)
            except Exception as exc:
                print(f"{sym} {tf} error: {exc}")
    if os.environ.get('PITCHFORK_STATUS'):
        print(json.dumps(status, indent=2))
        return
    if os.environ.get('HATCH_HOOK_DRY_RUN') != '1':
        json.dump(sorted(seen), open(STATE, 'w'))
        if fresh:
            new = not os.path.exists(JOURNAL)
            with open(JOURNAL, 'a') as f:
                if new:
                    f.write('time_utc,symbol,tf,candle,line,level,close,side\n')
                now = datetime.now(timezone.utc).isoformat()
                for e in fresh:
                    f.write(f"{now},{e['symbol']},{e['tf']},{e['candle']},{e['line']},"
                            f"{e['level']},{e['close']},{e['side']}\n")
    print(json.dumps(fresh))


if __name__ == '__main__':
    main()
