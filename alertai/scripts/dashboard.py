#!/usr/bin/env python3
"""Alertų puslapis planšetei (prototipas, 2026-12-21).

Grynas Python, be Muse: skaito esamus stebėjimo žurnalus
(~/workspace/xauusd-monitor/*.csv) ir vartų būseną (london_gate.py,
index_gate.py), sugeneruoja vieną statinį index.html su paskutiniais
įvykiais didelėmis raidėmis. Puslapis pats atsinaujina kas 60 s
(meta refresh); kad duomenys būtų švieži, šį skriptą (ir journal.py)
reikia paleisti periodiškai — cron/systemd, be jokių kreditų.

Vartai taikomi kaip alertams: auksas rodomas tik kai Londono range
vartai atviri, NQ/ES — tik po išėjimo iš nakties range; kripto visada.
Divergencijos kol kas nežurnaluojamos, todėl puslapyje jų nėra.
"""
import csv
import html
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Vilnius")
MON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "index.html")
MAX_EVENTS = 14


def gate(cmd):
    """Grąžina (atvira, aprašymas, išėjimo laikas 'HH:MM' arba None)."""
    try:
        r = subprocess.run([sys.executable] + cmd, capture_output=True,
                           text=True, timeout=30)
        text = (r.stdout or "").strip()
    except Exception as e:
        return True, f"vartų patikra nepavyko ({e})", None
    m = re.search(r"exited \w+ at (\d{2}:\d{2})", text)
    return text.startswith(("OPEN", "USTEC OPEN", "US500 OPEN")), text, \
        (m.group(1) if m else None)


def rows(name):
    path = os.path.join(MON, name)
    if not os.path.exists(path):
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def lt_time(iso):
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(TZ)
    except Exception:
        return None


def fmt(x, dec=2):
    try:
        return f"{float(x):,.{dec}f}".replace(",", " ")
    except Exception:
        return str(x)


def collect():
    events = []  # (datetime_lt, symbol, tipas, kryptis, detalės)
    for r in rows("journal.csv"):
        t = lt_time(r["time_utc"])
        if not t:
            continue
        tf = "M15" if r["symbol"] in ("BTCUSDT", "SOLUSDT") else "M5"
        events.append((t, r["symbol"], f"CHoCH {tf}", r["direction"],
                       f"lygis {fmt(r['level'])} · close {fmt(r['close'])}"
                       f" · RSI {r['rsi14']}"))
    for r in rows("crt-journal.csv"):
        t = lt_time(r["time_utc"])
        if t:
            events.append((t, r["symbol"], f"CRT {r['tf']}", r["direction"],
                           f"range {fmt(r['range_low'])}–{fmt(r['range_high'])}"
                           f" · sweep {fmt(r['sweep_extreme'])}"))
    for r in rows("inside-bar-journal.csv"):
        t = lt_time(r["time_utc"])
        if t:
            kind = "inside bar" if r["type"] == "inside_bar" else r["type"]
            events.append((t, r["symbol"], f"{kind} {r['tf']}", "",
                           f"mother {fmt(r['mother_low'])}–{fmt(r['mother_high'])}"
                           f" · close {fmt(r['close'])}"))
    for r in rows("pitchfork-journal.csv"):
        t = lt_time(r["time_utc"])
        if t:
            events.append((t, r["symbol"], f"Pitchfork {r['tf'].upper()}", "",
                           f"{r['line']} linija {fmt(r['level'])}"
                           f" · close {fmt(r['close'])} ({r['side']})"))
    events.sort(key=lambda e: e[0], reverse=True)
    return events


def visible(ev, gates, today):
    t, sym = ev[0], ev[1]
    if t.date() != today:
        return True  # senesni įvykiai rodomi kaip istorija
    if sym == "XAUUSD":
        open_, _, exited = gates["XAUUSD"]
        return open_ and exited and t.strftime("%H:%M") >= exited
    if sym in ("USTEC", "US500"):
        open_, _, exited = gates[sym]
        return open_ and exited and t.strftime("%H:%M") >= exited
    return True


def main():
    now = datetime.now(TZ)
    gates = {
        "XAUUSD": gate([os.path.join(os.path.dirname(os.path.abspath(__file__)), "london_gate.py"), "--status"]),
        "USTEC": gate([os.path.join(os.path.dirname(os.path.abspath(__file__)), "index_gate.py"), "USTEC", "--status"]),
        "US500": gate([os.path.join(os.path.dirname(os.path.abspath(__file__)), "index_gate.py"), "US500", "--status"]),
    }
    labels = {"XAUUSD": "Auksas · Londono range 09:00–12:00",
              "USTEC": "NQ · nakties range 01:00–09:00",
              "US500": "ES · nakties range 01:00–09:00"}
    cards = []
    for sym, (open_, text, _) in gates.items():
        cls = "open" if open_ else "closed"
        state = "ATVIRA" if open_ else "UŽDARYTA — internal"
        detail = re.sub(r"^(OPEN|CLOSED|USTEC OPEN|US500 OPEN)\s*", "", text)
        cards.append(f'<div class="gate {cls}"><div class="gate-name">'
                     f'{labels[sym]}</div><div class="gate-state">{state}</div>'
                     f'<div class="gate-detail">{html.escape(detail)}</div></div>')

    events = [e for e in collect() if visible(e, gates, now.date())]
    items = []
    for t, sym, kind, direction, detail in events[:MAX_EVENTS]:
        cls = {"bull": "bull", "bear": "bear"}.get(direction, "neutral")
        arrow = {"bull": "▲", "bear": "▼"}.get(direction, "●")
        day = "" if t.date() == now.date() else t.strftime("%m-%d ")
        items.append(
            f'<div class="ev {cls}"><div class="ev-time">{day}{t:%H:%M}</div>'
            f'<div class="ev-main"><span class="ev-sym">{sym}</span> '
            f'<span class="ev-kind">{html.escape(kind)}</span> '
            f'<span class="ev-dir">{arrow} {direction}</span>'
            f'<div class="ev-detail">{html.escape(detail)}</div></div></div>')

    page = f"""<!DOCTYPE html>
<html lang="lt"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="60">
<meta name="robots" content="noindex, nofollow">
<title>Alertai</title>
<style>
  * {{ margin:0; box-sizing:border-box; }}
  body {{ background:#0b0e13; color:#e8ecf1; font-family:system-ui,sans-serif;
         padding:2.2vmin 3vmin; }}
  header {{ display:flex; justify-content:space-between; align-items:baseline;
            margin-bottom:2vmin; }}
  h1 {{ font-size:4.2vmin; font-weight:700; }}
  .updated {{ font-size:2.4vmin; color:#8b95a5; }}
  .gates {{ display:grid; grid-template-columns:repeat(3,1fr); gap:1.6vmin;
            margin-bottom:2.4vmin; }}
  .gate {{ border-radius:1.6vmin; padding:1.8vmin 2vmin; background:#141a23;
           border-left:0.7vmin solid #3a4353; }}
  .gate.open {{ border-left-color:#2ea86a; }}
  .gate.closed {{ border-left-color:#c0453e; }}
  .gate-name {{ font-size:2.2vmin; color:#8b95a5; }}
  .gate-state {{ font-size:3.2vmin; font-weight:700; margin:0.4vmin 0; }}
  .gate-detail {{ font-size:2.2vmin; color:#aeb8c6; }}
  .ev {{ display:flex; gap:2.4vmin; align-items:baseline;
         padding:1.5vmin 2vmin; border-radius:1.4vmin; margin-bottom:1.1vmin;
         background:#11161f; border-left:0.7vmin solid #3a4353; }}
  .ev.bull {{ border-left-color:#2ea86a; }}
  .ev.bear {{ border-left-color:#c0453e; }}
  .ev-time {{ font-size:3.4vmin; font-weight:700; min-width:13vmin;
              font-variant-numeric:tabular-nums; }}
  .ev-sym {{ font-size:3.4vmin; font-weight:700; }}
  .ev-kind {{ font-size:2.8vmin; color:#aeb8c6; }}
  .ev-dir {{ font-size:2.8vmin; }}
  .bull .ev-dir {{ color:#3ecf82; }} .bear .ev-dir {{ color:#e0655e; }}
  .ev-detail {{ font-size:2.4vmin; color:#8b95a5; margin-top:0.3vmin; }}
  footer {{ margin-top:2vmin; font-size:2vmin; color:#5d6775; }}
</style></head><body>
<header><h1>Paskutiniai alertai</h1>
<div class="updated">atnaujinta {now:%H:%M} · Lietuvos laikas · kas minutę</div></header>
<div class="gates">{''.join(cards)}</div>
{''.join(items)}
<footer>Testinis stebėjimas, ne prekybos rekomendacija. Rodomi įvykiai po
range vartų; divergencijos kol kas nežurnaluojamos.</footer>
</body></html>"""
    with open(OUT, "w") as f:
        f.write(page)
    print(f"{OUT}: {len(events[:MAX_EVENTS])} įvykių, "
          f"vartai: " + ", ".join(
              f"{s}={'atvira' if g[0] else 'uždaryta'}"
              for s, g in gates.items()))


if __name__ == "__main__":
    main()
