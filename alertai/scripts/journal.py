#!/usr/bin/env python3
"""CHoCH žurnalas: įvykiai + indikatorių kontekstas + rezultatas po 30/60/120 min.
Paleidus atnaujina journal.csv (dedup pagal symbol+time), esamų eilučių neperrašo,
tik užpildo trūkstamus outcome laukus, kai duomenų jau pakanka."""
import csv, json, os, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

SYMBOLS = ["XAUUSD", "USTEC", "US500", "BTCUSDT", "SOLUSDT"]
# Kripto nuo 2026-12-19 stebima M15 (per daug triukšmo M5), auksas/indeksai lieka M5
TIMEFRAMES = {"BTCUSDT": "15m", "SOLUSDT": "15m"}
def timeframe(sym):
    return TIMEFRAMES.get(sym, "5m")
HERE = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(HERE, "..", "data", "journal.csv")
TZ = ZoneInfo("Europe/Vilnius")
FIELDS = ["symbol","time_lt","time_utc","direction","level","close","break_size",
          "rsi14","ema9","ema21","ema50","price_vs_ema50_pct","ema9_above_ema21",
          "macd_hist","atr14","bb_pct_b","bb_bandwidth_pct","rsi_divergence","macd_divergence",
          "ret30_pts","ret60_pts","ret120_pts","ret60_atr","mfe120_pts","mae120_pts","win60"]

def fetch(sym):
    tf = timeframe(sym)
    limit = 192 if tf == "15m" else 288
    url = f"https://biquote.io/api/{sym}/ohlc?interval={tf}&limit={limit}"
    req = urllib.request.Request(url, headers={"User-Agent":"choch-journal/1.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        data = json.load(r)
    return [b for b in reversed(data["bars"]) if not b.get("isOpen")]

def ema_series(vals, n):
    k = 2/(n+1); out=[]; e=None
    for v in vals:
        e = v if e is None else v*k + e*(1-k)
        out.append(e)
    return out

def rsi_series(closes, n=14):
    out=[None]*len(closes)
    if len(closes) <= n: return out
    gains=[]; losses=[]
    for i in range(1, n+1):
        d = closes[i]-closes[i-1]
        gains.append(max(d,0)); losses.append(max(-d,0))
    ag = sum(gains)/n; al = sum(losses)/n
    out[n] = 100 if al==0 else 100-100/(1+ag/al)
    for i in range(n+1, len(closes)):
        d = closes[i]-closes[i-1]
        ag = (ag*(n-1)+max(d,0))/n; al = (al*(n-1)+max(-d,0))/n
        out[i] = 100 if al==0 else 100-100/(1+ag/al)
    return out

def atr_series(bars, n=14):
    out=[None]*len(bars); trs=[]
    for i,b in enumerate(bars):
        if i==0: tr = b["high"]-b["low"]
        else:
            pc = bars[i-1]["close"]
            tr = max(b["high"]-b["low"], abs(b["high"]-pc), abs(b["low"]-pc))
        trs.append(tr)
    if len(bars) > n:
        a = sum(trs[1:n+1])/n; out[n]=a
        for i in range(n+1, len(bars)):
            a = (a*(n-1)+trs[i])/n; out[i]=a
    return out

def analyze(sym, bars):
    closes=[b["close"] for b in bars]
    ema9=ema_series(closes,9); ema21=ema_series(closes,21); ema50=ema_series(closes,50)
    ema12=ema_series(closes,12); ema26=ema_series(closes,26)
    macd=[a-b for a,b in zip(ema12,ema26)]; signal=ema_series(macd,9)
    hist=[a-b for a,b in zip(macd,signal)]
    rsi=rsi_series(closes); atr=atr_series(bars)
    swings=[]
    for i in range(2,len(bars)-2):
        if bars[i]["high"]>max(bars[j]["high"] for j in (i-2,i-1,i+1,i+2)):
            swings.append((i,"H",bars[i]["high"]))
        if bars[i]["low"]<min(bars[j]["low"] for j in (i-2,i-1,i+1,i+2)):
            swings.append((i,"L",bars[i]["low"]))
    # RSI/MACD divergencijos ties swing taškais (patvirtinama +2 žvakės)
    divergences=[]  # (confirm_idx, kind) kind: bull/bear, rsi/macd
    prevH=None; prevL=None
    for idx,kind,price in swings:
        if kind=="H":
            if prevH and rsi[idx] is not None and rsi[prevH[0]] is not None:
                if price>prevH[1] and rsi[idx]<rsi[prevH[0]]:
                    divergences.append((idx+2,"rsi_bear"))
                if price>prevH[1] and hist[idx]<hist[prevH[0]]:
                    divergences.append((idx+2,"macd_bear"))
            prevH=(idx,price)
        else:
            if prevL and rsi[idx] is not None and rsi[prevL[0]] is not None:
                if price<prevL[1] and rsi[idx]>rsi[prevL[0]]:
                    divergences.append((idx+2,"rsi_bull"))
                if price<prevL[1] and hist[idx]>hist[prevL[0]]:
                    divergences.append((idx+2,"macd_bull"))
            prevL=(idx,price)
    trend="unknown"; lastH=None; lastL=None; si=0; rows=[]
    for i,b in enumerate(bars):
        while si<len(swings) and swings[si][0]+2<=i:
            _,kind,price=swings[si]
            if kind=="H": lastH=price
            else: lastL=price
            si+=1
        c=b["close"]; event=None
        if trend!="bull" and lastH and c>lastH:
            if trend=="bear": event=("bull",lastH)
            trend="bull"; lastH=None
        elif trend!="bear" and lastL and c<lastL:
            if trend=="bull": event=("bear",lastL)
            trend="bear"; lastL=None
        if event:
            direction,level=event
            sign=1 if direction=="bull" else -1
            window=closes[i:i+20]
            mean=sum(window)/len(window)
            sd=(sum((x-mean)**2 for x in window)/len(window))**0.5
            upper,lower=mean+2*sd,mean-2*sd
            step = 2 if timeframe(sym) == "15m" else 6  # žvakės per 30 min
            def ret(k):
                return round(sign*(closes[i+k]-c),3) if i+k<len(closes) else ""
            fut=bars[i+1:i+4*step+1]
            mfe=round(sign*(max(x["high"] for x in fut)-c),3) if fut and sign>0 else \
                round(sign*(min(x["low"] for x in fut)-c),3) if fut else ""
            mae=round(sign*(min(x["low"] for x in fut)-c),3) if fut and sign>0 else \
                round(sign*(max(x["high"] for x in fut)-c),3) if fut else ""
            r60=ret(2*step)
            dt=datetime.fromisoformat(b["openTime"].replace("Z","+00:00")).astimezone(TZ)
            rows.append({
                "symbol":sym,"time_lt":dt.strftime("%Y-%m-%d %H:%M"),"time_utc":b["openTime"],
                "direction":direction,"level":level,"close":c,
                "break_size":round(sign*(c-level),3),
                "rsi14":round(rsi[i],1) if rsi[i] is not None else "",
                "ema9":round(ema9[i],3),"ema21":round(ema21[i],3),"ema50":round(ema50[i],3),
                "price_vs_ema50_pct":round((c/ema50[i]-1)*100,3),
                "ema9_above_ema21":int(ema9[i]>ema21[i]),
                "macd_hist":round(hist[i],4),
                "atr14":round(atr[i],3) if atr[i] else "",
                "bb_pct_b":round((c-lower)/(upper-lower),3) if upper>lower else "",
                "bb_bandwidth_pct":round((upper-lower)/mean*100,3) if mean else "",
                "rsi_divergence":next((k.split("_")[1] for ci,k in reversed(divergences)
                                       if k.startswith("rsi") and i-12<=ci<=i),""),
                "macd_divergence":next((k.split("_")[1] for ci,k in reversed(divergences)
                                        if k.startswith("macd") and i-12<=ci<=i),""),
                "ret30_pts":ret(step),"ret60_pts":r60,"ret120_pts":ret(4*step),
                "ret60_atr":round(r60/atr[i],3) if r60!="" and atr[i] else "",
                "mfe120_pts":mfe,"mae120_pts":mae,
                "win60":int(r60>0) if r60!="" else "",
            })
    return rows

def latest_divergence(sym):
    bars=fetch(sym); closes=[b["close"] for b in bars]
    rsi=rsi_series(closes)
    macd=[a-b for a,b in zip(ema_series(closes,12),ema_series(closes,26))]
    hist=[a-b for a,b in zip(macd,ema_series(macd,9))]
    swings=[]
    for i in range(2,len(bars)-2):
        if bars[i]["high"]>max(bars[j]["high"] for j in (i-2,i-1,i+1,i+2)):
            swings.append((i,"H",bars[i]["high"]))
        if bars[i]["low"]<min(bars[j]["low"] for j in (i-2,i-1,i+1,i+2)):
            swings.append((i,"L",bars[i]["low"]))
    divs=[]; prevH=None; prevL=None
    for idx,kind,price in swings:
        if kind=="H":
            if prevH and rsi[idx] is not None and rsi[prevH[0]] is not None:
                if price>prevH[1] and rsi[idx]<rsi[prevH[0]]:
                    divs.append({"type":"rsi_bear","swing_time":bars[idx]["openTime"],
                                 "confirm_time":bars[idx+2]["openTime"],"price":price,
                                 "prev_price":prevH[1],"rsi":round(rsi[idx],1),
                                 "prev_rsi":round(rsi[prevH[0]],1)})
                if price>prevH[1] and hist[idx]<hist[prevH[0]]:
                    divs.append({"type":"macd_bear","swing_time":bars[idx]["openTime"],
                                 "confirm_time":bars[idx+2]["openTime"],"price":price,
                                 "prev_price":prevH[1]})
            prevH=(idx,price)
        else:
            if prevL and rsi[idx] is not None and rsi[prevL[0]] is not None:
                if price<prevL[1] and rsi[idx]>rsi[prevL[0]]:
                    divs.append({"type":"rsi_bull","swing_time":bars[idx]["openTime"],
                                 "confirm_time":bars[idx+2]["openTime"],"price":price,
                                 "prev_price":prevL[1],"rsi":round(rsi[idx],1),
                                 "prev_rsi":round(rsi[prevL[0]],1)})
                if price<prevL[1] and hist[idx]>hist[prevL[0]]:
                    divs.append({"type":"macd_bull","swing_time":bars[idx]["openTime"],
                                 "confirm_time":bars[idx+2]["openTime"],"price":price,
                                 "prev_price":prevL[1]})
            prevL=(idx,price)
    return {"symbol":sym,"last_close":closes[-1],
            "latest_divergence":divs[-1] if divs else None}

def main():
    existing={}
    if os.path.exists(CSV_PATH):
        with open(CSV_PATH, newline="") as f:
            for row in csv.DictReader(f):
                existing[(row["symbol"],row["time_utc"])]=row
    new=0; updated=0
    for sym in SYMBOLS:
        for row in analyze(sym, fetch(sym)):
            key=(row["symbol"],row["time_utc"])
            if key not in existing:
                existing[key]={k:str(row.get(k,"")) for k in FIELDS}; new+=1
            else:
                for k in FIELDS:
                    if existing[key].get(k,"")=="" and str(row.get(k,""))!="":
                        existing[key][k]=str(row[k]); updated+=1
    rows=sorted(existing.values(), key=lambda r:(r["time_utc"],r["symbol"]))
    with open(CSV_PATH,"w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=FIELDS); w.writeheader(); w.writerows(rows)
    done=[r for r in rows if r["win60"]!=""]
    wins=sum(int(r["win60"]) for r in done)
    print(f"Žurnalas: {len(rows)} įvykių (naujų {new}, papildytų laukų {updated}); "
          f"su 60 min rezultatu {len(done)}, iš jų kryptis pasitvirtino {wins} "
          f"({wins/len(done)*100:.0f}%)" if done else f"Žurnalas: {len(rows)} įvykių")
    for sym in SYMBOLS:
        d=[r for r in done if r["symbol"]==sym]
        if d:
            w=sum(int(r["win60"]) for r in d)
            avg=sum(float(r["ret60_atr"]) for r in d if r["ret60_atr"]!="")/len(d)
            print(f"  {sym}: {len(d)} įvykių, pasitvirtino {w} ({w/len(d)*100:.0f}%), "
                  f"vid. judesys per 60 min {avg:+.2f} ATR")

if __name__=="__main__":
    main()
